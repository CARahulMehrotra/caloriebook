import streamlit as st
from supabase import create_client

st.set_page_config(page_title="CalorieBook", page_icon="🍛")
st.title("🍛 CalorieBook")
st.caption("Test version. Calories are approximate. Not medical advice.")


def get_client():
    # One client per person. Never share a client between people,
    # or one person's login could leak to another.
    if "sb" not in st.session_state:
        st.session_state.sb = create_client(
            st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"]
        )
    return st.session_state.sb


sb = get_client()

# ---------- Logged in ----------
if st.session_state.get("user"):
    top1, top2 = st.columns([3, 1])
    top1.write("Logged in: " + st.session_state.user.email)
    if top2.button("Log out"):
        try:
            sb.auth.sign_out()
        except Exception:
            pass
        st.session_state.clear()
        st.rerun()

    st.subheader("Search food")
    q = st.text_input("Type a food (English or Hindi)", placeholder="roti, dal, दाल, chai")

    # Remove characters that can break the search filter
    clean = q.strip()
    for ch in [",", "(", ")", "%", "*", ":", '"']:
        clean = clean.replace(ch, " ")
    clean = clean.strip()

    try:
        query = sb.table("foods").select(
            "name, unit_name, unit_grams, kcal_per_unit, verified"
        )
        if clean:
            query = query.or_(f"name.ilike.%{clean}%,aliases.ilike.%{clean}%")
        result = query.order("name").limit(50).execute()
        rows = result.data
        if rows:
            st.caption(f"{len(rows)} found")
            for r in rows:
                flag = "" if r["verified"] else " (unverified)"
                st.write(
                    f"**{r['name']}**: {r['kcal_per_unit']} kcal per "
                    f"{r['unit_name']} (about {r['unit_grams']} g){flag}"
                )
        else:
            st.info("No match. Try another spelling.")
    except Exception as e:
        st.error("Could not read the food list. Log out, log in again, and retry.")
        st.code(str(e))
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
