package com.herbaraj.app;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;

public class HerbaDatabase extends SQLiteOpenHelper {
    private static final String DB_NAME = "herbaraj_mobile.db";
    private static final int DB_VERSION = 1;

    public HerbaDatabase(Context context) {
        super(context, DB_NAME, null, DB_VERSION);
    }

    private static String nowIso() {
        SimpleDateFormat sdf = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US);
        sdf.setTimeZone(TimeZone.getTimeZone("UTC"));
        return sdf.format(new Date());
    }

    @Override
    public void onCreate(SQLiteDatabase db) {
        db.execSQL(
            "CREATE TABLE IF NOT EXISTS customers (" +
            "id INTEGER PRIMARY KEY AUTOINCREMENT," +
            "name TEXT NOT NULL," +
            "email TEXT DEFAULT ''," +
            "phone TEXT DEFAULT ''," +
            "age INTEGER," +
            "gender TEXT DEFAULT ''," +
            "height_cm REAL," +
            "goal TEXT DEFAULT ''," +
            "secondary_goals TEXT DEFAULT ''," +
            "starting_weight_kg REAL," +
            "current_weight_kg REAL," +
            "program_start_date TEXT DEFAULT ''," +
            "latest_feeling TEXT DEFAULT ''," +
            "status TEXT DEFAULT 'active'," +
            "consent_status TEXT DEFAULT 'pending'," +
            "next_follow_up_at TEXT DEFAULT ''," +
            "notes TEXT DEFAULT ''," +
            "created_at TEXT NOT NULL," +
            "updated_at TEXT NOT NULL)"
        );

        db.execSQL(
            "CREATE TABLE IF NOT EXISTS readings (" +
            "id INTEGER PRIMARY KEY AUTOINCREMENT," +
            "customer_id INTEGER NOT NULL," +
            "measured_at TEXT NOT NULL," +
            "source_type TEXT DEFAULT 'manual'," +
            "body_weight_kg REAL," +
            "bmi REAL," +
            "body_fat_percent REAL," +
            "muscle_rate_percent REAL," +
            "body_water_percent REAL," +
            "bmr_kcal REAL," +
            "visceral_fat REAL," +
            "subcutaneous_fat_percent REAL," +
            "protein_mass_kg REAL," +
            "source_notes TEXT DEFAULT ''," +
            "FOREIGN KEY(customer_id) REFERENCES customers(id) ON DELETE CASCADE)"
        );
    }

    @Override
    public void onConfigure(SQLiteDatabase db) {
        super.onConfigure(db);
        db.setForeignKeyConstraintsEnabled(true);
    }

    @Override
    public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {
        onCreate(db);
    }

    public JSONArray listCustomers(String query) throws Exception {
        JSONArray arr = new JSONArray();
        SQLiteDatabase db = getReadableDatabase();
        String sql = "SELECT * FROM customers";
        String[] args = null;
        if (query != null && !query.trim().isEmpty()) {
            String q = "%" + query.trim() + "%";
            sql += " WHERE name LIKE ? OR email LIKE ? OR phone LIKE ? OR goal LIKE ?";
            args = new String[]{q, q, q, q};
        }
        sql += " ORDER BY updated_at DESC, name ASC";
        try (Cursor c = db.rawQuery(sql, args)) {
            while (c.moveToNext()) {
                arr.put(cursorRowToJson(c));
            }
        }
        return arr;
    }

    public JSONObject saveCustomer(JSONObject obj) throws Exception {
        SQLiteDatabase db = getWritableDatabase();
        String now = nowIso();
        ContentValues cv = new ContentValues();
        cv.put("name", obj.optString("name", "").trim());
        cv.put("email", obj.optString("email", "").trim());
        cv.put("phone", obj.optString("phone", "").trim());
        putNullableInt(cv, "age", obj);
        cv.put("gender", obj.optString("gender", "").trim());
        putNullableDouble(cv, "height_cm", obj);
        cv.put("goal", obj.optString("goal", "").trim());
        cv.put("secondary_goals", obj.optString("secondary_goals", "").trim());
        putNullableDouble(cv, "starting_weight_kg", obj);
        putNullableDouble(cv, "current_weight_kg", obj);
        cv.put("program_start_date", obj.optString("program_start_date", "").trim());
        cv.put("latest_feeling", obj.optString("latest_feeling", "").trim());
        cv.put("status", obj.optString("status", "active").trim());
        cv.put("consent_status", obj.optString("consent_status", "granted").trim());
        cv.put("next_follow_up_at", obj.optString("next_follow_up_at", "").trim());
        cv.put("notes", obj.optString("notes", "").trim());
        cv.put("updated_at", now);

        long id = obj.optLong("id", 0);
        if (id > 0) {
            db.update("customers", cv, "id=?", new String[]{String.valueOf(id)});
        } else {
            cv.put("created_at", now);
            id = db.insertOrThrow("customers", null, cv);
        }
        try (Cursor cur = db.rawQuery("SELECT * FROM customers WHERE id=?", new String[]{String.valueOf(id)})) {
            if (cur.moveToFirst()) {
                return cursorRowToJson(cur);
            }
        }
        obj.put("id", id);
        return obj;
    }

    public boolean deleteCustomer(long id) {
        SQLiteDatabase db = getWritableDatabase();
        return db.delete("customers", "id=?", new String[]{String.valueOf(id)}) > 0;
    }

    public JSONObject addReading(JSONObject obj) throws Exception {
        SQLiteDatabase db = getWritableDatabase();
        String now = nowIso();
        long cid = obj.getLong("customer_id");
        ContentValues cv = new ContentValues();
        cv.put("customer_id", cid);
        cv.put("measured_at", obj.optString("measured_at", "").isEmpty() ? now : obj.optString("measured_at"));
        cv.put("source_type", obj.optString("source_type", "manual"));
        putNullableDouble(cv, "body_weight_kg", obj);
        putNullableDouble(cv, "bmi", obj);
        putNullableDouble(cv, "body_fat_percent", obj);
        putNullableDouble(cv, "muscle_rate_percent", obj);
        putNullableDouble(cv, "body_water_percent", obj);
        putNullableDouble(cv, "bmr_kcal", obj);
        putNullableDouble(cv, "visceral_fat", obj);
        putNullableDouble(cv, "subcutaneous_fat_percent", obj);
        putNullableDouble(cv, "protein_mass_kg", obj);
        cv.put("source_notes", obj.optString("source_notes", ""));

        long rid = db.insertOrThrow("readings", null, cv);
        ContentValues upd = new ContentValues();
        upd.put("updated_at", now);
        String rawWt = obj.optString("body_weight_kg", "").trim();
        if (!rawWt.isEmpty() && !obj.isNull("body_weight_kg")) {
            try {
                upd.put("current_weight_kg", Double.parseDouble(rawWt));
            } catch (NumberFormatException ignored) {}
        }
        db.update("customers", upd, "id=?", new String[]{String.valueOf(cid)});
        obj.put("id", rid);
        obj.put("measured_at", cv.getAsString("measured_at"));
        return obj;
    }

    public JSONArray listReadings(long customerId) throws Exception {
        JSONArray arr = new JSONArray();
        SQLiteDatabase db = getReadableDatabase();
        try (Cursor c = db.rawQuery(
                "SELECT * FROM readings WHERE customer_id=? ORDER BY measured_at DESC, id DESC LIMIT 30",
                new String[]{String.valueOf(customerId)})) {
            while (c.moveToNext()) {
                arr.put(cursorRowToJson(c));
            }
        }
        return arr;
    }

    private static void putNullableDouble(ContentValues cv, String key, JSONObject obj) {
        if (obj.has(key) && !obj.isNull(key)) {
            String raw = obj.optString(key, "").trim();
            if (!raw.isEmpty()) {
                try {
                    cv.put(key, Double.parseDouble(raw));
                    return;
                } catch (NumberFormatException ignored) {}
            }
        }
        cv.putNull(key);
    }

    private static void putNullableInt(ContentValues cv, String key, JSONObject obj) {
        if (obj.has(key) && !obj.isNull(key)) {
            String raw = obj.optString(key, "").trim();
            if (!raw.isEmpty()) {
                try {
                    cv.put(key, Integer.parseInt(raw));
                    return;
                } catch (NumberFormatException ignored) {}
            }
        }
        cv.putNull(key);
    }

    private static JSONObject cursorRowToJson(Cursor c) throws Exception {
        JSONObject row = new JSONObject();
        int cols = c.getColumnCount();
        for (int i = 0; i < cols; i++) {
            String name = c.getColumnName(i);
            int type = c.getType(i);
            if (type == Cursor.FIELD_TYPE_NULL) {
                row.put(name, JSONObject.NULL);
            } else if (type == Cursor.FIELD_TYPE_INTEGER) {
                row.put(name, c.getLong(i));
            } else if (type == Cursor.FIELD_TYPE_FLOAT) {
                row.put(name, c.getDouble(i));
            } else {
                row.put(name, c.getString(i));
            }
        }
        return row;
    }
}
