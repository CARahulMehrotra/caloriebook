import re
from datetime import datetime, timedelta, timezone

import streamlit as st
from supabase import create_client

st.set_page_config(page_title="CalorieBook", page_icon="🍛")
st.title("🍛 CalorieBook")
st.caption("Test version. Calories are approximate. Not medical advice.")

# India has no daylight saving, so a fixed +5:30 offset is safe.
IST = timezone(timedelta(hours=5, minutes=30))
MEALS = ["Breakfast", "Lunch", "Dinner", "Snack"]
PLACEHOLDER = "-- Select a food --"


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

    top1, top2 = st.columns([3, 1])
    top1.write("Logged in: " + user.email)
    if top2.button("Log out"):
        try:
            sb.auth.sign_out()
        except Exception:
            pass
        st.session_state.clear()
        st.rerun()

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
    st.stop()

# ---------- Logged out ----------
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
    email2 = st.text_input("Email", key="signup_email")
    password2 = st.text_input(
        "Password (at least 6 characters)", type="password", key="signup_password"
    )
    if st.button("Create account"):
        if not email2 or len(password2) < 6:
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
