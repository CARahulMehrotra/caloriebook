import streamlit as st

st.set_page_config(page_title="CalorieBook", page_icon="🍛")

st.title("🍛 CalorieBook")
st.write("Hello! The app is working.")

if "count" not in st.session_state:
    st.session_state.count = 0

if st.button("Tap me"):
    st.session_state.count += 1

st.write(f"Taps: {st.session_state.count}")
