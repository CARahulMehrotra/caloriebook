import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

import streamlit as st
from supabase import create_client

st.set_page_config(page_title="CalorieBook", page_icon="🍛")
st.title("🍛 CalorieBook")

# India has no daylight saving, so a fixed +5:30 offset is safe.
IST = timezone(timedelta(hours=5, minutes=30))
MEALS = ["Breakfast", "Lunch", "Dinner", "Snack"]
PLACEHOLDER = "-- Select a food --"
GEMINI_MODEL = "gemini-3.5-flash-lite"

TESTER_WARNING = (
    "**This is a test version for family and friends. Adults (18+) only.**\n\n"
    "- Calories are approximate. Food values are still being checked.\n"
    "- This is a food diary. It is not medical or diet advice. "
    "See a doctor or dietitian for health advice.\n"
    "- **Voice input goes to Google AI. This is a free service, and people at "
    "Google may read what you say. Do not say anything personal or private.** "
    "Your voice recording is not saved by this app.\n"
    "- Your email and diary entries are stored on Supabase servers. "
    "Only you can see your own diary in the app.\n"
    "- You can erase your diary with the Delete my data button at the bottom."
)


def get_client():
    # One client per person. Never share a client between people,
    # or one person's login could leak to another.
    if "sb" not in st.session_state:
        st.session_state.sb = create_client(
            st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"]
        )
    return st.session_state.sb


def rank(food, q):
    """0 = best match. 4 = match inside a word only (weak)."""
    ql = q.lower()
    name = food["name"].lower()
    aliases = (food.get("aliases") or "").lower()
    if name.startswith(ql):
        return 0
    if any(a.strip().startswith(ql) for a in aliases.split(";")):
        return 1
    words = [w for w in re.split(r"[;\s/()]+", name + " " + aliases) if w]
    if any(w.startswith(ql) for w in words):
        return 2
    if ql in name:
        return 3
    return 4


sb = get_client()

# ---------- Logged in ----------
if st.session_state.get("user"):
    user = st.session_state.user
    today_date = datetime.now(IST).date()
    today = today_date.isoformat()
    week_start = (today_date - timedelta(days=6)).isoformat()

    st.caption("Test version. Calories are approximate. Not medical advice.")

    top1, top2 = st.columns([3, 1])
    top1.write("Logged in: " + user.email)
    if top2.button("Log out"):
        try:
            sb.auth.sign_out()
        except Exception:
            pass
        st.session_state.clear()
        st.rerun()

    with st.expander("About this test version"):
        st.markdown(TESTER_WARNING)

    if st.session_state.get("msg"):
        st.success(st.session_state.pop("msg"))

    # ----- Read the last 7 days once -----
    try:
        week = (
            sb.table("diary_entries")
            .select("id, entry_date, meal, food_name, unit_name, quantity, kcal")
            .gte("entry_date", week_start)
            .order("created_at", desc=True)
            .execute()
            .data
        )
    except Exception as e:
        week = []
        st.error("Could not read your diary. Log out, log in again, and retry.")
        st.code(str(e))

    entries = [e for e in week if e["entry_date"] == today]
    entries.reverse()  # oldest first for today's list

    # ----- Today's diary -----
    st.subheader("Today")
    total = sum(e["kcal"] for e in entries)
    st.metric("Total today (approx.)", f"{round(total)} kcal")

    for e in entries:
        c1, c2 = st.columns([5, 1])
        c1.write(
            f"**{e['meal']}**: {e['food_name']}, {e['quantity']:g} x "
            f"{e['unit_name']} = {round(e['kcal'])} kcal"
        )
        if c2.button("Delete", key=f"del_{e['id']}"):
            try:
                sb.table("diary_entries").delete().eq("id", e["id"]).execute()
                st.session_state["msg"] = "Entry deleted."
                st.rerun()
            except Exception as ex:
                st.error("Delete failed.")
                st.code(str(ex))
    if not entries:
        st.info("Nothing logged today.")

    # ----- Recent meals -----
    st.subheader("Recent meals")
    recent = []
    seen = set()
    for e in week:  # newest first
        key = (e["food_name"], e["unit_name"], e["quantity"])
        if key not in seen:
            seen.add(key)
            recent.append(e)
        if len(recent) >= 8:
            break

    if not recent:
        st.caption("Meals you log will show here for one-tap adding.")
    else:
        re_meal = st.selectbox("Add recent meal to", MEALS, key="re_meal")
        for i, e in enumerate(recent):
            r1, r2 = st.columns([5, 2])
            r1.write(f"{e['food_name']}, {e['quantity']:g} x {e['unit_name']}")
            if r2.button("Add again", key=f"re_{i}"):
                try:
                    f = (
                        sb.table("foods")
                        .select("name, unit_name, kcal_per_unit")
                        .eq("name", e["food_name"])
                        .execute()
                        .data
                    )
                    if not f:
                        st.error("This food is no longer in the food list.")
                    else:
                        f = f[0]
                        sb.table("diary_entries").insert(
                            {
                                "user_id": user.id,
                                "entry_date": today,
                                "meal": re_meal,
                                "food_name": f["name"],
                                "unit_name": f["unit_name"],
                                "quantity": e["quantity"],
                                "kcal": round(e["quantity"] * f["kcal_per_unit"], 1),
                            }
                        ).execute()
                        st.session_state["msg"] = f"Added again: {f['name']}."
                        st.rerun()
                except Exception as ex:
                    st.error("Could not add.")
                    st.code(str(ex))

    # ----- Add food -----
    st.subheader("Add food")
    q = st.text_input(
        "Search (English or Hindi)", placeholder="roti, dal, दाल, chai", key="q"
    )
    clean = q.strip()
    for ch in [",", "(", ")", "%", "*", ":", '"']:
        clean = clean.replace(ch, " ")
    clean = clean.strip()

    foods = []
    try:
        query = sb.table("foods").select(
            "name, aliases, unit_name, unit_grams, kcal_per_unit, verified"
        )
        if clean:
            query = query.or_(f"name.ilike.%{clean}%,aliases.ilike.%{clean}%")
        foods = query.order("name").limit(100).execute().data
    except Exception as e:
        st.error("Could not read the food list. Log out, log in again, and retry.")
        st.code(str(e))

    if clean and foods:
        foods.sort(key=lambda f: (rank(f, clean), f["name"]))
        good = [f for f in foods if rank(f, clean) <= 3]
        if good:
            foods = good

    if not foods:
        st.info("No match. Try another spelling.")
    else:
        by_name = {f["name"]: f for f in foods}
        names = list(by_name.keys())
        if len(names) == 1:
            choice = st.selectbox("Pick a food", names)
        else:
            choice = st.selectbox("Pick a food", [PLACEHOLDER] + names)

        if choice == PLACEHOLDER:
            st.caption("Choose a food from the list above.")
        else:
            food = by_name[choice]
            st.caption(
                f"1 unit = {food['unit_name']} (about {food['unit_grams']} g) = "
                f"{food['kcal_per_unit']} kcal"
                + ("" if food["verified"] else ". Value not yet verified.")
            )

            qty = st.number_input(
                f"How many units? ({food['unit_name']})",
                min_value=0.25,
                max_value=20.0,
                value=1.0,
                step=0.25,
            )
            meal = st.selectbox("Meal", MEALS)
            kcal = round(qty * food["kcal_per_unit"], 1)
            st.write(f"**This entry: about {round(kcal)} kcal**")

            if st.button("Save to diary"):
                try:
                    sb.table("diary_entries").insert(
                        {
                            "user_id": user.id,
                            "entry_date": today,
                            "meal": meal,
                            "food_name": food["name"],
                            "unit_name": food["unit_name"],
                            "quantity": qty,
                            "kcal": kcal,
                        }
                    ).execute()
                    st.session_state["msg"] = f"Saved: {food['name']}."
                    st.rerun()
                except Exception as e:
                    st.error("Save failed.")
                    st.code(str(e))

    # ----- Last 7 days -----
    st.subheader("Last 7 days")
    for i in range(7):
        d = today_date - timedelta(days=i)
        day_total = sum(e["kcal"] for e in week if e["entry_date"] == d.isoformat())
        label = d.strftime("%a %d %b")
        if day_total > 0:
            st.write(f"{label}: **{round(day_total)} kcal**")
        else:
            st.write(f"{label}: no entries")

    # ----- TEMPORARY: Gemini connection tests (remove later) -----
    with st.expander("Developer test (temporary)"):
        st.caption("Sends the word 'ready' to Gemini. No personal data.")
        try:
            gkey = str(st.secrets["GEMINI_API_KEY"]).strip()
            st.caption(f"Key length: {len(gkey)}. Starts with: {gkey[:3]}")
        except Exception:
            gkey = ""
            st.error("GEMINI_API_KEY is missing from secrets.")

        if st.button("Test 1: with Google library"):
            try:
                from google import genai

                gclient = genai.Client(api_key=gkey)
                resp = gclient.models.generate_content(
                    model=GEMINI_MODEL,
                    contents="Reply with the single word: ready",
                )
                st.success("Gemini replied: " + str(resp.text))
            except Exception as e:
                st.error("Test 1 failed.")
                st.code(str(e))

        if st.button("Test 2: direct request, no library"):
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                + GEMINI_MODEL
                + ":generateContent"
            )
            body = json.dumps(
                {
                    "contents": [
                        {"parts": [{"text": "Reply with the single word: ready"}]}
                    ]
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": gkey,
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    data = json.loads(r.read().decode("utf-8"))
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                st.success("Direct request worked. Gemini replied: " + str(text))
            except urllib.error.HTTPError as e:
                st.error(f"Test 2 failed. HTTP {e.code}")
                st.code(e.read().decode("utf-8", errors="replace"))
            except Exception as e:
                st.error("Test 2 failed.")
                st.code(str(e))

    # ----- Delete my data -----
    st.divider()
    st.subheader("Delete my data")
    st.caption(
        "This erases all your diary entries for good. It does not delete your "
        "login account. Ask the app owner to delete the account."
    )
    sure = st.checkbox("I understand. Erase all my diary entries.", key="sure")
    if st.button("Delete my data", disabled=not sure):
        try:
            sb.table("diary_entries").delete().eq("user_id", user.id).execute()
            st.session_state["msg"] = "All your diary entries were deleted."
            st.session_state.pop("sure", None)
            st.rerun()
        except Exception as e:
            st.error("Delete failed.")
            st.code(str(e))
    st.stop()

# ---------- Logged out ----------
st.warning(TESTER_WARNING)

tab_login, tab_signup = st.tabs(["Log in", "Sign up"])

with tab_login:
    email = st.text_input("Email", key="login_email")
    password = st.text_input("Password", type="password", key="login_password")
    if st.button("Log in"):
        if not email or not password:
            st.warning("Enter email and password.")
        else:
            try:
                res = sb.auth.sign_in_with_password(
                    {"email": email.strip(), "password": password}
                )
                st.session_state.user = res.user
                st.rerun()
            except Exception as e:
                st.error("Login failed.")
                st.code(str(e))

with tab_signup:
    st.caption("By creating an account you accept the test notice above.")
    email2 = st.text_input("Email", key="signup_email")
    password2 = st.text_input(
        "Password (at least 6 characters)", type="password", key="signup_password"
    )
    adult = st.checkbox("I am 18 or older.", key="signup_adult")
    if st.button("Create account"):
        if not adult:
            st.warning("This app is for adults (18+) only. Tick the box to continue.")
        elif not email2 or len(password2) < 6:
            st.warning("Enter an email and a password of at least 6 characters.")
        else:
            try:
                res = sb.auth.sign_up(
                    {"email": email2.strip(), "password": password2}
                )
                if res.session:
                    st.session_state.user = res.user
                    st.rerun()
                else:
                    st.info(
                        "Account created. Check your email for a confirmation "
                        "link, click it, then come back and log in."
                    )
            except Exception as e:
                st.error("Sign up failed.")
                st.code(str(e))
