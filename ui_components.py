"""
UI Components for Tableau Dashboard Assistant
Handles all Streamlit UI rendering and styling
"""

import streamlit as st
import pandas as pd
from typing import List, Dict, Optional

class UIComponents:
    """Handles all UI rendering and styling for the application"""
    
    @staticmethod
    def setup_page_config():
        """Configure Streamlit page settings"""
        st.set_page_config(
            page_title="Analytics Chatbot",
            layout="wide",
            initial_sidebar_state="collapsed"
        )
    
    @staticmethod
    def render_base_styling():
        """Render base CSS styling"""
        st.markdown("""
        <style>
            /* Hide Streamlit's toolbar contents (Deploy button), but not the header itself */
            div[data-testid="stToolbar"] { display: none !important; }
            
            .launch-button-container { 
                position: fixed; bottom: 20px; right: 20px; z-index: 1000; 
            }
            .launch-button { 
                background: #000080; color: white; border-radius: 10px; 
                padding: 12px 24px; font-weight: 500; font-size: 1.1rem; 
                box-shadow: 0 4px 12px rgba(0,0,0,0.15); 
            }
            a { text-decoration: none; }
            .stButton > button { 
                background-color: #000080; color: white; border-radius: 8px; 
                padding: 10px 20px; border: 2px solid transparent; 
                transition: border-color 0.3s ease; 
            }
            .stButton > button:hover { 
                border-color: #000080; background-color: #00005a; 
            }
        </style>
        """, unsafe_allow_html=True)
    
    @staticmethod
    def render_analysis_page_styling():
        """Render styling for analysis pages with visible navy toolbar"""
        st.markdown("""
            <style>
            /* Show and style the header/toolbar for analysis pages */
            .stApp > header {
                background-color: #000080 !important;
                height: 2.875rem;
                display: flex !important;
                align-items: center;
                padding-left: 1rem;
            }
            
            /* Hide only the Deploy button, keep the toolbar visible */
            div[data-testid="stToolbar"] {
                display: flex !important;
                visibility: hidden;
            }
            
            /* Add custom title to the toolbar */
            .stApp > header::before {
                content: "Analysis Chatbot";
                color: white;
                font-size: 1.2rem;
                font-weight: 600;
                margin-left: 1rem;
                visibility: visible;
            }
            
            /* Adjust main content to account for visible header */
            .stApp {
                border: 5px solid #000080; 
                border-radius: 10px; 
                box-sizing: border-box;
                height: 100vh; 
                overflow: hidden;
            }
            
            .main .block-container { 
                padding: 2rem; 
                overflow-y: auto; 
                height: calc(100vh - 2.875rem - 10px);
                margin-top: 0;
            }
            </style>
        """, unsafe_allow_html=True)
    
    @staticmethod
    def render_app_frame_styling():
        """Render styling for the main app frame"""
        st.markdown("""
            <style>
            .stApp > header { background-color: #000080; }
            .stApp {
                border: 5px solid #000080; border-radius: 10px; box-sizing: border-box;
                height: 100vh; overflow: hidden;
            }
            .main .block-container { 
                padding: 2rem; overflow-y: auto; height: calc(100vh - 10px); 
            }
            </style>
        """, unsafe_allow_html=True)
    
    @staticmethod
    def render_home_page():
        """Render the home page with launch button"""
        st.markdown(
            '<div class="launch-button-container">'
            '<a href="?action=start" target="_self">'
            '<div class="launch-button">💬 Analysis Chatbot</div>'
            '</a></div>', 
            unsafe_allow_html=True
        )
    
    @staticmethod
    def render_mode_selection():
        """Render mode selection step"""
        # Apply analysis page styling (with visible toolbar)
        UIComponents.render_analysis_page_styling()
        
        st.title("🤖 Analytics Chatbot")
        st.info("Hi there! I can help you with a guided analysis of your Tableau data or answer a specific question.")
        
        # Import here to avoid circular import
        from core_logic import initialize_tableau_connection
        
        with st.spinner("Connecting to Tableau Server and fetching workbook details..."):
            state = st.session_state.chat_state
            if state.auth_token is None:
                if not initialize_tableau_connection():
                    st.button("Retry Connection", on_click=UIComponents.reset_to_home)
                    return False
        
        st.success("✅ Successfully connected to Tableau!")
        option = st.radio("Choose an option:", ["Guided Analysis", "Custom Q&A"], key="mode_selection")
        
        if st.button("Continue"):
            state.selected_mode = option
            state.step = 2
            st.rerun()
        
        return True
    
    @staticmethod
    def render_worksheet_selection(state):
        """Render worksheet selection step"""
        st.subheader("Guided Analysis")
        view_names = [view['name'] for view in state.available_views if view['name'].lower() != 'raw_data']
        
        if view_names:
            selection = st.selectbox("1. Choose a worksheet to explore:", view_names)
            if st.button("Next"):
                state.selected_chart = selection
                state.step = 3
                st.rerun()
        else:
            st.error("No analyzable worksheets found in the workbook.")
            UIComponents.render_final_actions()
    
    @staticmethod
    def render_analysis_type_selection(state):
        """Render analysis type selection step"""
        # Import here to avoid circular import
        from core_logic import ANALYSIS_TYPES
        
        st.subheader("Guided Analysis")
        st.write(f"Worksheet: **{state.selected_chart}**")
        analysis_type = st.selectbox("2. Are you looking for a Spike or a Dip?", ANALYSIS_TYPES)
        
        if st.button("Detect Events"):
            state.analysis_type = analysis_type
            state.step = 4
            st.rerun()
    
    @staticmethod
    def render_event_detection(state):
        """Render event detection step"""
        st.subheader("Guided Analysis")
        st.write(f"3. Fetching data and detecting **{state.analysis_type}s**...")
        
        # Import here to avoid circular import
        from core_logic import get_view_crosstab_data, detect_specific_anomalies, TABLEAU_CONFIG
        
        with st.spinner(f"Fetching data and detecting {state.analysis_type.lower()}s..."):
            selected_view = next((v for v in state.available_views if v['name'] == state.selected_chart), None)
            
            if selected_view:
                df = get_view_crosstab_data(
                    TABLEAU_CONFIG["tableau_server_url"], 
                    TABLEAU_CONFIG["api_version"],
                    state.site_id, 
                    selected_view['id'], 
                    state.auth_token
                )
                state.chart_data = df
                anomalies = detect_specific_anomalies(df, state.analysis_type)
                state.detected_anomalies = anomalies
            else:
                st.error("Selected worksheet not found.")
                UIComponents.render_final_actions()
                return
        
        if state.detected_anomalies:
            st.success(f"Found {len(state.detected_anomalies)} potential {state.analysis_type.lower()}(s).")
            state.step = 5
            st.rerun()
        else:
            st.warning(f"No significant '{state.analysis_type}' events detected with the current settings.")
            UIComponents.render_final_actions()
    
    @staticmethod
    def render_event_selection(state):
        """Render event selection step"""
        st.subheader("Guided Analysis")
        st.write("4. Select a specific event to analyze:")
        anomaly_options = [a['description'] for a in state.detected_anomalies]
        selected_desc = st.selectbox("Detected Events:", anomaly_options)
        
        # Import here to avoid circular import
        from core_logic import run_langgraph_analysis
        
        if st.button("🤖 Analyze this Event with Gemini"):
            state.selected_anomaly = next(a for a in state.detected_anomalies if a['description'] == selected_desc)
            langgraph_result = run_langgraph_analysis()
            
            if langgraph_result:
                state.langgraph_result = langgraph_result
                state.step = 6
                st.rerun()
    
    @staticmethod
    def render_analysis_results(state):
        """Render analysis results step"""
        st.subheader(f"Analysis of {state.analysis_type}")
        
        if state.langgraph_result:
            col1, col2 = st.columns(2)
            
            with col1:
                st.info(f"**Executive Summary:**\n\n{state.langgraph_result.get('executive_summary', 'N/A')}")
            
            with col2:
                st.success(f"**Key Insights:**\n\n{state.langgraph_result.get('insight', 'N/A')}")
            
            with st.expander("Show Full Gemini AI Analysis"):
                st.write("**Q&A Response:**", state.langgraph_result.get('qna_answer', 'N/A'))
                st.write("**Validation:**", state.langgraph_result.get('validation', 'N/A'))
                
                if 'delta_df' in state.langgraph_result and not state.langgraph_result['delta_df'].empty:
                    st.write("**Delta Analysis Data:**")
                    st.dataframe(state.langgraph_result['delta_df'])
        
        st.markdown("---")
        col1, col2 = st.columns(2)
        
        with col1:
            if st.button("Deep Dive Further", use_container_width=True):
                state.step = 7
                st.rerun()
        
        with col2:
            if st.button("End Session", use_container_width=True):
                UIComponents.reset_to_home()
    
    @staticmethod
    def render_deep_dive_selection(state):
        """Render deep dive dimension selection"""
        st.subheader("Deep Dive Analysis")
        available_cols = [col for col in state.chart_data.columns if state.chart_data[col].dtype == 'object']
        selections = st.multiselect("Select dimensions to group by for a deeper look:", available_cols)
        
        if st.button("Run Deep Dive Analysis"):
            if selections:
                state.selected_columns = selections
                state.step = 8
                st.rerun()
            else:
                st.warning("Please select at least one dimension.")
    
    @staticmethod
    def render_deep_dive_results(state):
        """Render deep dive analysis results"""
        st.subheader(f"Deep Dive: {', '.join(state.selected_columns)}")
        
        try:
            numeric_cols = state.chart_data.select_dtypes(include=['number']).columns
            
            if not numeric_cols.empty:
                grouped_analysis = state.chart_data.groupby(state.selected_columns)[numeric_cols.tolist()].mean().round(2)
                st.info(f"Showing the average of numeric columns grouped by {', '.join(state.selected_columns)}:")
                st.dataframe(grouped_analysis)
            else:
                st.info(f"Showing counts grouped by {', '.join(state.selected_columns)}:")
                st.dataframe(state.chart_data.groupby(state.selected_columns).size().reset_index(name='count'))
        
        except Exception as e:
            st.error(f"Could not perform deep dive: {e}")
        
        UIComponents.render_final_actions()
    
    @staticmethod
    def render_qa_input(state):
        """Render Q&A input step"""
        st.subheader("Custom Q&A with AI Agent")
        
        if state.raw_data is not None:
            with st.expander("Click to see available columns in 'raw_data' sheet"):
                st.code(f"{', '.join(state.raw_data.columns)}")
            
            prompt = st.text_area(
                "Ask a question about your 'raw_data':", 
                placeholder="e.g., 'What is the total count per Priority?' or 'Show me the top 5 rows'"
            )
            
            if st.button("Ask AI Agent"):
                if prompt:
                    state.qa_prompt = prompt
                    state.step = 3
                    st.rerun()
                else:
                    st.warning("Please enter a question.")
        else:
            st.warning("The 'raw_data' sheet was not found in the workbook, so Q&A is unavailable.")
            UIComponents.render_final_actions()
    
    @staticmethod
    def render_qa_results(state):
        """Render Q&A results"""
        st.subheader("AI Agent Analysis")
        
        # Import here to avoid circular import
        from core_logic import call_llm
        
        with st.spinner("AI agent is thinking..."):
            prompt_for_llm = f"""
            You are a helpful data analyst. A user has a pandas DataFrame with the following characteristics:
            - Shape: {state.raw_data.shape}
            - Columns: {', '.join(state.raw_data.columns)}
            - Data head:\n{state.raw_data.head().to_markdown()}

            The user's question is: "{state.qa_prompt}"

            Provide a concise, natural language answer to the user's question.
            """
            response = call_llm(prompt_for_llm)
        
        st.success("**AI Agent Response:**")
        st.markdown(response)
        UIComponents.render_final_actions()
    
    @staticmethod
    def render_final_actions():
        """Render final action buttons"""
        st.markdown("---")
        st.info("What would you like to do next?")
        col1, col2 = st.columns(2)
        
        with col1:
            if st.button("Start New Analysis", key="start_over", use_container_width=True):
                UIComponents.reset_to_home()
        
        with col2:
            if st.button("End Session", key="end_session", use_container_width=True):
                UIComponents.reset_to_home()
    
    @staticmethod
    def reset_to_home():
        """Reset application state to home page"""
        from core_logic import ChatState
        for key in list(st.session_state.keys()):
            del st.session_state[key]
        st.session_state.chat_state = ChatState(step=0)
        st.rerun()
    
    @staticmethod
    def run_guided_analysis_flow(state):
        """Run the complete guided analysis flow"""
        # Apply analysis page styling for all guided analysis steps
        UIComponents.render_analysis_page_styling()
        
        if state.step == 2:
            UIComponents.render_worksheet_selection(state)
        elif state.step == 3:
            UIComponents.render_analysis_type_selection(state)
        elif state.step == 4:
            UIComponents.render_event_detection(state)
        elif state.step == 5:
            UIComponents.render_event_selection(state)
        elif state.step == 6:
            UIComponents.render_analysis_results(state)
        elif state.step == 7:
            UIComponents.render_deep_dive_selection(state)
        elif state.step == 8:
            UIComponents.render_deep_dive_results(state)
    
    @staticmethod
    def run_qa_flow(state):
        """Run the complete Q&A flow"""
        # Apply analysis page styling for all Q&A steps
        UIComponents.render_analysis_page_styling()
        
        if state.step == 2:
            UIComponents.render_qa_input(state)
        elif state.step == 3:
            UIComponents.render_qa_results(state)
    
    @staticmethod
    def run_agent_flow(state):
        """Main UI flow controller"""
        if state.step == 1:
            if not UIComponents.render_mode_selection():
                return
        elif state.selected_mode == "Guided Analysis":
            UIComponents.run_guided_analysis_flow(state)
        elif state.selected_mode == "Custom Q&A":
            UIComponents.run_qa_flow(state)