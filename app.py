import streamlit as st
from supabase import create_client

st.set_page_config(page_title="CalorieBook", page_icon="🍛")
st.title("🍛 CalorieBook")
st.caption("Connection test. Not the real app yet.")


@st.cache_resource
def get_client():
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])


try:
    supabase = get_client()
except Exception as e:
    st.error("Could not connect to Supabase. Check your Streamlit secrets.")
    st.code(str(e))
    st.stop()

st.subheader("Save a test note")
note = st.text_input("Type any note")

if st.button("Save to database"):
    if note.strip() == "":
        st.warning("Type something first.")
    else:
        try:
            supabase.table("test_rows").insert({"note": note.strip()}).execute()
            st.success("Saved.")
        except Exception as e:
            st.error("Save failed.")
            st.code(str(e))

st.subheader("Saved notes (latest 10)")
try:
    result = (
        supabase.table("test_rows")
        .select("id, note, created_at")
        .order("id", desc=True)
        .limit(10)
        .execute()
    )
    if result.data:
        st.table(result.data)
    else:
        st.info("No notes yet.")
except Exception as e:
    st.error("Could not read notes.")
    st.code(str(e))
