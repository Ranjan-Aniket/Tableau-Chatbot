"""
Main Application Runner for Tableau Dashboard Assistant
This is the entry point to run the complete application
"""

import streamlit as st
from core_logic import ChatState
from ui_components import UIComponents

def main():
    """Main function to run the application."""
    
    # Setup page configuration
    UIComponents.setup_page_config()
    
    # Render base styling on every run
    UIComponents.render_base_styling()
    
    # Initialize session state if not exists
    if 'chat_state' not in st.session_state:
        st.session_state.chat_state = ChatState()
    
    state = st.session_state.chat_state
    
    # Handle URL parameters for launching the app
    if "action" in st.query_params and st.query_params.action == "start":
        state.step = 1
        # Clear the query params to avoid re-triggering
        st.query_params.clear()
    
    if state.step == 0:
        # Home page with launch button
        UIComponents.render_home_page()
    else:
        # App page with custom frame styling
        UIComponents.render_app_frame_styling()
        UIComponents.run_agent_flow(state)

if __name__ == "__main__":
    main()