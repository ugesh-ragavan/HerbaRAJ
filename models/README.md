# Custom Wake Word Models (`inba_v4/models/`)

Place your custom-trained **`hey_inba.onnx`** `openWakeWord` model in this folder:

```text
inba_v4/models/hey_inba.onnx
```

- `core/wake_word.py` checks `INBA_WAKE_MODEL` (env var) → `inba_v4/models/hey_inba.onnx` → `openwakeword` built-in `hey_inba*.onnx`.
- If `hey_inba.onnx` is not present yet, INBA v4 automatically falls back to `hey_jarvis` so wake-word gating still works out of the box.
- To train `hey_inba.onnx`, use the official `openWakeWord` automatic synthetic-speech training notebook with target phrase `"hey inba"` and export the `.onnx` file here.
