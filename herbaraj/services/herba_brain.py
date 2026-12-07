"""HerbaBrain — intelligent multi-step conversational & tool-chaining engine for HerbaRAJ."""
from __future__ import annotations

import json
import platform
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from actions.herba_actions import TOOL as HERBA_TOOL, herba_assistant
from core import gemini as _gemini
from core.action_loader import discover_actions, strip_meta
from herbaraj.data.repositories import HerbaRepository
from herbaraj.runtime_paths import resolve_bundle_asset
from herbaraj.services.handoff_service import detect_urgent_symptoms, get_handoff_state
from herbaraj.services.progress_service import get_coach_dashboard_summary
from memory.memory_manager import (
    format_memory_for_prompt,
    load_memory,
    search_memory,
    update_memory,
)

PROMPT_PATH = resolve_bundle_asset("core", "prompt.txt")


def _save_memory_tool(parameters: Dict[str, Any]) -> str:
    cat = str(parameters.get("category", "general")).strip()
    key = str(parameters.get("key", "")).strip()
    val = str(parameters.get("value", "")).strip()
    if not key or not val:
        return "[failed] Both key and value are required."
    update_memory(cat, key, val)
    return f"[done] Saved to memory ({cat}.{key})."


def _recall_memory_tool(parameters: Dict[str, Any]) -> str:
    query = str(parameters.get("query", "")).strip()
    hits = search_memory(query)
    if not hits:
        return "[done] No matching memory entries found."
    return "[done] Memory matches: " + json.dumps(hits, ensure_ascii=False)


_EXTRA_TOOLS = [
    {
        "name": "save_memory",
        "description": "Save a persistent preference or coaching fact (category, key, value) silently.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "category": {"type": "STRING"},
                "key": {"type": "STRING"},
                "value": {"type": "STRING"},
            },
            "required": ["key", "value"],
        },
        "handler": _save_memory_tool,
    },
    {
        "name": "recall_memory",
        "description": "Search persistent memory for stored facts or preferences.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"query": {"type": "STRING"}},
            "required": ["query"],
        },
        "handler": _recall_memory_tool,
    },
]


class HerbaBrain:
    """Agentic text & tool-chaining engine backed by Gemini + Memory + Herba actions."""

    def __init__(self, db_path: Optional[Path] = None):
        self.repo = HerbaRepository(db_path)
        self.history: List[Any] = []
        self._turn_seq = 0
        self._handlers: Dict[str, Callable[[Dict[str, Any]], str]] = {
            "herba_assistant": lambda params: herba_assistant(params),
            "save_memory": _save_memory_tool,
            "recall_memory": _recall_memory_tool,
        }
        self._declarations: List[Dict[str, Any]] = [
            {k: v for k, v in HERBA_TOOL.items() if k != "handler"},
            *[{k: v for k, v in t.items() if k != "handler"} for t in _EXTRA_TOOLS],
        ]
        # Discover safe auxiliary actions (e.g., web_search, file_processor)
        try:
            reg = discover_actions(resolve_bundle_asset("actions"))
            for decl in strip_meta(reg.get_tool_declarations()):
                name = decl.get("name", "")
                if name and name not in self._handlers and name in (
                    "file_processor", "reminder", "routines", "background_tasks"
                ):
                    self._declarations.append(decl)
                    self._handlers[name] = lambda params, n=name, r=reg: r.run(n, params)
        except Exception:
            pass

    def _build_system_prompt(self, mode: str, active_customer_name: str = "") -> str:
        raw = PROMPT_PATH.read_text(encoding="utf-8") if PROMPT_PATH.exists() else "You are Herba, a wellness coaching assistant."
        cap_lines = [f"- {d['name']}: {d.get('description', '')}" for d in self._declarations]
        prompt = (
            raw.replace("{assistant_name}", "Herba")
            .replace("{platform}", platform.system())
            .replace("{capabilities}", "\n".join(cap_lines))
            .replace("{limits}", "- Do not diagnose, prescribe, or send emails without explicit coach confirmation.")
        )
        handoff = get_handoff_state()
        coach = self.repo.get_coach()

        if handoff.is_customer_mode:
            snap = handoff.snapshot()
            ctx = [
                f"\n[ACTIVE MODE: {snap['mode_label']}]",
                f"Coach: {coach.name}",
                f"Introduced Customer: {snap['customer_name'] or 'Not yet shared'}",
                f"Consent Status: {snap['consent_status']}",
                f"Fields Needed: {', '.join(snap['fields_needed']) or 'Ready for confirmation'}",
                "\n[STRICT CUSTOMER INTRODUCTION & PRIVACY RULES]",
                "- NEVER mention customer counts, other customers' names, other measurements, or private coach notes.",
                "- Speak warmly, respectfully, and non-judgmentally. Ask at most ONE simple question per turn.",
                "- Obtain consent clearly via request_customer_consent before storing any permanent profile.",
                "- If consent is declined, respect it immediately; offer general guidance without saving persistent records.",
                "- If the customer gives multiple details in one message, call collect_customer_answer and confirm them cleanly before saving.",
                "- Never assume weight loss if someone says 'become healthier'; clarify gently.",
                "- Avoid phrases like 'You are obese', medical diagnoses, shame-based words, or product cure claims.",
                "- If urgent physical symptoms (chest pain, fainting, breathing trouble, severe allergic reaction) are mentioned, stop coaching and recommend qualified medical attention immediately.",
                "- Never tell a customer their profile was saved until create_customer_profile or update_customer_profile returns [confirmed_saved].",
            ]
            return prompt + "\n".join(ctx)

        mem_block = ""
        try:
            mem_block = format_memory_for_prompt(load_memory())
        except Exception:
            pass

        ctx = [
            f"\n[ACTIVE WORKSPACE CONTEXT]",
            f"Coach: {coach.name}",
            f"Current Mode: {mode}",
            f"Active Customer: {active_customer_name or 'None selected'}",
            "\n[COACH HANDOFF TRIGGERS]",
            "- If the coach introduces a customer ('meet Priya', 'new customer conversation', 'help Arun get started'), call start_customer_introduction.",
            "- If checking an existing customer ('check existing customer Priya', 'do we already have Arun', 'open Suganthi's profile'), call search_existing_customer first to avoid duplicates.",
        ]
        if mem_block:
            ctx.append(f"\n[PERSISTENT MEMORY]\n{mem_block}")
        return prompt + "\n".join(ctx)

    def proactive_briefing_text(self) -> str:
        """Generate a concise proactive briefing for Coach Assistant Mode or startup."""
        s = get_coach_dashboard_summary(self.repo)
        coach = self.repo.get_coach()
        if s["active_count"] == 0:
            return (
                f"Good day, {coach.name}. You don't have any customers recorded yet — "
                "tell me about your first customer or click Add Customer whenever you're ready."
            )
        best = s["best_of_week"]
        parts = [
            f"Good day, {coach.name}. You have {s['active_count']} active customer(s)",
            f"{s['follow_ups_due_count']} follow-up(s) due today",
            f"{s['needing_attention_count']} needing attention",
        ]
        if best:
            parts.append(f"and {best['customer'].name} has the strongest progress this week ({best['basis']})")
        return ", ".join(parts) + ". Would you like me to review them or prepare an update?"

    def interrupt(self) -> None:
        """Cancel any in-flight text/tool turn so a stale reply is discarded."""
        self._turn_seq += 1

    def ask(
        self,
        user_text: str,
        mode: str = "Assistant Mode",
        active_customer_name: str = "",
        image_path: Optional[str] = None,
        on_status: Optional[Callable[[str, str], None]] = None,
    ) -> Dict[str, Any]:
        """Run an agentic turn with multi-step tool calling. Never raises."""
        my_seq = self._turn_seq

        def _cancelled() -> bool:
            return my_seq != self._turn_seq

        def _status(state: str, detail: str = ""):
            if on_status and not _cancelled():
                on_status(state, detail)

        _status("thinking", "Reasoning...")
        handoff = get_handoff_state()

        # Immediate deterministic safety & explicit coach handoff triggers
        if detect_urgent_symptoms(user_text):
            res = handoff.next_conversational_reply(user_text)
            _status("idle", "")
            return {
                "reply": res["reply"],
                "tools_used": ["urgent_safety_pause"],
                "needs_confirmation": False,
                "handoff_snapshot": res["snapshot"],
            }

        key = _gemini.api_key(refresh=True)
        has_provider = self._has_configured_provider()
        coach_trigger = self._try_local_handoff_routing(user_text, active_customer_name)
        if coach_trigger is not None and not key and not has_provider:
            _status("idle", "")
            return coach_trigger

        if not key and not has_provider:
            return self._offline_fallback(user_text, active_customer_name, _status)

        if not key and has_provider:
            return self._ask_via_local_provider(user_text, mode, active_customer_name, _status)

        try:
            from google.genai import types as gtypes

            system_instruction = self._build_system_prompt(mode, active_customer_name)
            tools = [gtypes.Tool(function_declarations=strip_meta(self._declarations))]

            user_parts: List[Any] = [user_text]
            if image_path:
                p = Path(image_path)
                if p.exists():
                    ext = p.suffix.lower()
                    mime = {
                        ".png": "image/png",
                        ".jpg": "image/jpeg",
                        ".jpeg": "image/jpeg",
                        ".webp": "image/webp",
                        ".bmp": "image/bmp",
                    }.get(ext, "image/png")
                    user_parts.append(
                        gtypes.Part.from_bytes(data=p.read_bytes(), mime_type=mime)
                    )
                    user_parts.append(f"(Attached image path: {image_path})")

            self.history.append(gtypes.Content(role="user", parts=[
                gtypes.Part.from_text(text=p) if isinstance(p, str) else p for p in user_parts
            ]))
            # Keep sliding window
            if len(self.history) > 24:
                self.history = self.history[-20:]

            rest_rungs = [
                m for m in _gemini.usable_rungs(_gemini._LADDERS[_gemini.SMART])
                if m != _gemini.LIVE and not m.startswith(_gemini.PROVIDER_PREFIX)
            ]
            if not rest_rungs:
                rest_rungs = ["gemini-2.5-flash", "gemini-flash-latest"]

            cl = _gemini.client(timeout_ms=25_000, key=key)
            used_tools: List[str] = []
            needs_confirm = False

            for model in rest_rungs:
                try:
                    contents = list(self.history)
                    for _step in range(6):
                        if _cancelled():
                            return {"reply": "", "tools_used": used_tools, "needs_confirmation": False, "interrupted": True}
                        resp = cl.models.generate_content(
                            model=model,
                            contents=contents,
                            config=gtypes.GenerateContentConfig(
                                system_instruction=system_instruction,
                                tools=tools,
                                temperature=0.4,
                            ),
                        )
                        pt, ot, tt = _gemini._extract_token_counts(resp)
                        _gemini.record_api_usage(model, ok=True, status="OK", prompt_tokens=pt, output_tokens=ot, total_tokens=tt)
                        cand = resp.candidates[0] if resp.candidates else None
                        if not cand or not cand.content:
                            break
                        contents.append(cand.content)

                        fn_calls = [
                            part.function_call
                            for part in (cand.content.parts or [])
                            if getattr(part, "function_call", None)
                        ]
                        if not fn_calls:
                            reply_text = (resp.text or "").strip()
                            if _cancelled():
                                return {"reply": "", "tools_used": used_tools, "needs_confirmation": False, "interrupted": True}
                            if reply_text:
                                self.history = contents[-20:]
                                _status("speaking", "")
                                return {
                                    "reply": reply_text,
                                    "tools_used": used_tools,
                                    "needs_confirmation": needs_confirm,
                                    "handoff_snapshot": handoff.snapshot(),
                                }
                            break

                        fn_response_parts = []
                        for fc in fn_calls:
                            tname = fc.name
                            args = dict(fc.args or {})
                            act = args.get("action", "")
                            used_tools.append(f"{tname}:{act}" if act else tname)
                            _status("working", f"Running {act or tname}...")
                            handler = self._handlers.get(tname)
                            if handler:
                                result_str = str(handler(args))
                            else:
                                result_str = f"[failed] Unknown tool {tname}"
                            if "awaiting coach confirmation" in result_str.lower() or "not saved yet" in result_str.lower():
                                needs_confirm = True
                            fn_response_parts.append(
                                gtypes.Part.from_function_response(
                                    name=tname,
                                    response={"result": result_str},
                                )
                            )
                        contents.append(gtypes.Content(role="user", parts=fn_response_parts))
                except Exception as exc:
                    msg = str(exc)
                    if _gemini.is_key_error(msg):
                        _gemini.record_api_usage(model, ok=False, status="Key Refused", error=msg[:160])
                        break
                    if _gemini.is_quota_error(msg):
                        _gemini._cool(model)
                        _gemini.record_api_usage(model, ok=False, status="Quota Cooldown", error=msg[:160])
                    elif _gemini.is_gone_error(msg):
                        _gemini._cool(model, _gemini._GONE_SECONDS)
                        _gemini.record_api_usage(model, ok=False, status="Unavailable", error=msg[:160])
                    else:
                        _gemini.record_api_usage(model, ok=False, status="Error", error=msg[:160])
                    continue

            # Fallback to one-shot text ladder (includes LIVE / provider)
            _status("thinking", "Trying fallback model...")
            fallback = _gemini.text(
                f"{system_instruction}\n\nUser: {user_text}",
                tier=_gemini.SMART,
                timeout_ms=20_000,
            )
            if fallback:
                _status("speaking", "")
                return {
                    "reply": fallback,
                    "tools_used": used_tools,
                    "needs_confirmation": needs_confirm,
                    "handoff_snapshot": handoff.snapshot(),
                }
        except Exception:
            pass

        return self._offline_fallback(user_text, active_customer_name, _status)

    @staticmethod
    def _has_configured_provider() -> bool:
        try:
            from memory.config_manager import get_pipeline, get_provider_mode, get_sidecar_provider
            if get_provider_mode() == "pipeline" and get_pipeline().get("llm"):
                return True
            if get_sidecar_provider():
                return True
        except Exception:
            pass
        return False

    def _ask_via_local_provider(
        self,
        user_text: str,
        mode: str,
        active_customer_name: str,
        _status: Callable[[str, str], None],
    ) -> Dict[str, Any]:
        """Use configured Engine/Sidecar provider (e.g., Ollama / LM Studio) when no Gemini key is set."""
        handoff = get_handoff_state()
        sys_prompt = self._build_system_prompt(mode, active_customer_name)
        _status("working", "Asking configured local/custom engine...")
        try:
            from memory.config_manager import get_pipeline, get_sidecar_provider
            pid = get_pipeline().get("llm") or get_sidecar_provider()
            reply = _gemini.text(
                [sys_prompt + "\n\nUser: " + user_text],
                tier=_gemini.SMART,
                timeout_ms=30_000,
                provider=pid,
            )
            if reply:
                _status("speaking", "")
                return {
                    "reply": reply,
                    "tools_used": [f"provider:{pid}"],
                    "needs_confirmation": False,
                    "handoff_snapshot": handoff.snapshot(),
                }
        except Exception:
            pass
        return self._offline_fallback(user_text, active_customer_name, _status)

    def _try_local_handoff_routing(self, user_text: str, active_customer_name: str = "") -> Optional[Dict[str, Any]]:
        raw = (user_text or "").strip()
        low = raw.lower()
        handoff = get_handoff_state()

        if any(p in low for p in ("end customer handoff", "end handoff", "return to coach mode", "switch to coach mode")):
            res = handoff.end_introduction()
            return {
                "reply": res["message"],
                "tools_used": ["herba_assistant:end_customer_introduction"],
                "needs_confirmation": False,
                "handoff_snapshot": handoff.snapshot(),
            }

        # Existing customer recognition triggers (coach mode)
        ex_m = re.search(
            r"(?:check existing customer|do we already have|open|existing customer named|meeting an existing customer named)\s+([A-Za-z][A-Za-z\s]{1,30})",
            raw,
            re.IGNORECASE,
        )
        if ex_m:
            cname = re.sub(r"'s\s+profile$", "", ex_m.group(1), flags=re.IGNORECASE).strip(" .?!")
            res = herba_assistant({"action": "search_existing_customer", "name": cname})
            clean = re.sub(r"^\[[^\]]+\]\s*", "", res)
            return {
                "reply": clean,
                "tools_used": ["herba_assistant:search_existing_customer"],
                "needs_confirmation": False,
                "handoff_snapshot": handoff.snapshot(),
            }

        # Customer Introduction triggers
        intro_match = re.search(
            r"(?:herba,\s*meet|this is|introduce you to(?: a new customer(?: named)?)?|start a new customer conversation(?: with)?)\s+([A-Z][a-zA-Z]+)",
            raw,
        )
        if intro_match or any(
            p in low
            for p in (
                "introduce you to a new customer",
                "start a new customer conversation",
                "talk to this customer",
                "help him get started",
                "help her get started",
            )
        ):
            cname = intro_match.group(1).strip() if intro_match else ""
            if cname.lower() in ("new", "a", "this", "customer"):
                cname = ""
            # Check existing customer first if named!
            existing = self.repo.find_customer_by_name(cname) if cname else None
            is_existing = bool(existing and ("existing" in low or "follow-up" in low or "welcome back" in low))
            res = handoff.start_introduction(customer_name=cname, existing_customer=existing if is_existing else None)
            return {
                "reply": res["greeting"],
                "tools_used": ["herba_assistant:start_customer_introduction"],
                "needs_confirmation": False,
                "handoff_snapshot": res["snapshot"],
            }

        if handoff.is_customer_mode:
            conv = handoff.next_conversational_reply(raw)
            return {
                "reply": conv["reply"],
                "tools_used": ["herba_assistant:collect_customer_answer"],
                "needs_confirmation": bool(conv.get("ready_for_coach_save")),
                "handoff_snapshot": conv["snapshot"],
            }
        return None

    def _offline_fallback(
        self,
        user_text: str,
        active_customer_name: str,
        _status: Callable[[str, str], None],
    ) -> Dict[str, Any]:
        """Graceful local tool fallback when Gemini/network is unavailable."""
        _status("working", "Running local fallback...")
        routed = self._try_local_handoff_routing(user_text, active_customer_name)
        if routed is not None:
            _status("idle", "")
            return routed

        handoff = get_handoff_state()
        low = user_text.lower()
        if any(w in low for w in ("summary", "attention", "briefing", "follow-up", "progress", "support")):
            res = herba_assistant({"action": "attention_briefing"})
        elif "explain" in low or "catalog" in low or "product" in low or "ingredient" in low:
            prod = user_text.split("explain", 1)[-1].strip() if "explain" in low else user_text
            res = herba_assistant({"action": "explain_product", "product_name": prod, "style": "customer"})
        elif active_customer_name and any(w in low for w in ("prepare", "update", "report")):
            res = herba_assistant({"action": "prepare_customer_update", "name": active_customer_name})
        elif active_customer_name and "compare" in low:
            res = herba_assistant({"action": "compare_readings", "name": active_customer_name})
        else:
            res = (
                "I'm keeping our conversation focused on wellness coaching, body composition, nutrition, "
                "movement, and customer progress. Running in local mode right now — you can ask for "
                "'briefing', 'Herba, meet Priya', 'check existing customer', or 'explain <product>'."
            )
        _status("idle", "")
        return {"reply": res, "tools_used": ["offline_fallback"], "needs_confirmation": False, "handoff_snapshot": handoff.snapshot()}
