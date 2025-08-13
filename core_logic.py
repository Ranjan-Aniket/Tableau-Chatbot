"""
Core Logic for Tableau Dashboard Assistant
Handles Tableau connection, anomaly detection, and AI-powered analysis
"""

import pandas as pd
import requests
import xml.etree.ElementTree as ET
import urllib.parse
import json
import warnings
import urllib3
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Tuple, TypedDict, Any
from io import StringIO

# LangChain and LangGraph imports
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, END
import numpy as np
from datetime import datetime

warnings.simplefilter("ignore")
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ============================================================================
# CONFIGURATION
# ============================================================================

def load_config(filepath: str) -> Dict:
    """Loads a JSON configuration file."""
    try:
        with open(filepath, 'r') as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"Configuration file not found at: {filepath}")
        return {}
    except json.JSONDecodeError:
        print(f"Error decoding JSON from the configuration file: {filepath}")
        return {}

TABLEAU_CONFIG = load_config("tableau_config.json")
GEMINI_API_KEY = "AIzaSyDsKZt_kOyxMbjTsHKiIUbRB-ZYKA3tM5I"
WORKBOOK_NAME = "FRO Dashboard_Updated"
ANALYSIS_TYPES = ["Spike", "Dip"]

# ============================================================================
# DATA CLASSES
# ============================================================================

@dataclass
class ChatState:
    # UI Flow State
    step: int = 0
    selected_mode: Optional[str] = None
    
    # User Selections
    selected_chart: Optional[str] = None
    analysis_type: Optional[str] = None
    selected_columns: List[str] = field(default_factory=list)
    selected_anomaly: Optional[Dict] = None
    qa_prompt: Optional[str] = None

    # Tableau Connection & Data
    auth_token: Optional[str] = None
    site_id: Optional[str] = None
    workbook_id: Optional[str] = None
    available_views: List[dict] = field(default_factory=list)
    chart_data: Optional[pd.DataFrame] = None
    raw_data: Optional[pd.DataFrame] = None
    
    # Analysis Results
    detected_anomalies: List[Dict] = field(default_factory=list)
    langgraph_result: Optional[Dict] = None

@dataclass
class AGUIMessage:
    type: str
    content: Optional[str] = None
    prompt: Optional[str] = None
    input_type: Optional[str] = None
    options: Optional[List[str]] = None

class AnalysisState(TypedDict):
    df: pd.DataFrame
    metric: str
    current_month: str
    prev_months: List[str]
    group_columns: List[str]
    agg_func: str
    user_question: str
    prompt: str
    delta_df: pd.DataFrame
    insight: str
    validation: str
    executive_summary: str
    qna_answer: str

# ============================================================================
# LLM SETUP
# ============================================================================

def setup_llm():
    """Setup the Gemini LLM for all agents"""
    return ChatGoogleGenerativeAI(
        model="gemini-1.5-flash",
        google_api_key=GEMINI_API_KEY,
        temperature=0
    )

def call_llm(prompt):
    """Helper function to call LLM"""
    llm = setup_llm()
    try:
        response = llm.invoke(prompt)
        return response.content
    except Exception as e:
        return f"Error: {e}"

# ============================================================================
# TABLEAU API FUNCTIONS
# ============================================================================

def sign_in(server_url, api_version, username, password, content_url=""):
    """Sign in to Tableau Server"""
    url = f"{server_url}/api/{api_version}/auth/signin"
    headers = {"Content-Type": "application/xml"}
    payload = f"""
        <tsRequest>
            <credentials name="{username}" password="{password}">
                <site contentUrl="{content_url}"/>
            </credentials>
        </tsRequest>
    """
    response = requests.post(url, headers=headers, data=payload, verify=False)
    if response.status_code == 200:
        root = ET.fromstring(response.text)
        namespace = {'ts': 'http://tableau.com/api'}
        auth_token = root.find(".//ts:credentials", namespace).attrib['token']
        site_id = root.find(".//ts:site", namespace).attrib['id']
        return auth_token, site_id
    else:
        raise Exception(f"Failed to sign in (Status Code: {response.status_code}): {response.text}")

def get_workbook_id(server_url, api_version, site_id, auth_token, workbook_name):
    """Get workbook ID by name"""
    encoded_workbook_name = urllib.parse.quote_plus(workbook_name)
    url = f"{server_url}/api/{api_version}/sites/{site_id}/workbooks?filter=name:eq:{encoded_workbook_name}"
    headers = {"X-Tableau-Auth": auth_token}
    response = requests.get(url, headers=headers, verify=False)
    if response.status_code == 200:
        root = ET.fromstring(response.text)
        namespace = {'ts': 'http://tableau.com/api'}
        workbook_element = root.find(".//ts:workbook", namespace)
        if workbook_element is not None:
            return workbook_element.attrib['id']
        else:
            raise Exception(f"Workbook '{workbook_name}' not found")
    else:
        raise Exception(f"Failed to fetch workbooks: {response.text}")

def get_workbook_views(server_url, api_version, site_id, workbook_id, auth_token):
    """Get all views/worksheets in a workbook"""
    url = f"{server_url}/api/{api_version}/sites/{site_id}/workbooks/{workbook_id}/views"
    headers = {"X-Tableau-Auth": auth_token}
    response = requests.get(url, headers=headers, verify=False)
    
    if response.status_code == 200:
        root = ET.fromstring(response.text)
        namespace = {'ts': 'http://tableau.com/api'}
        
        views_data = []
        for view_elem in root.findall(".//ts:view", namespace):
            view_info = {
                'id': view_elem.attrib.get('id'),
                'name': view_elem.attrib.get('name'),
                'contentUrl': view_elem.attrib.get('contentUrl')
            }
            views_data.append(view_info)
        return views_data
    else:
        raise Exception(f"Failed to get workbook sheets: {response.text}")

def get_view_crosstab_data(server_url, api_version, site_id, view_id, auth_token):
    """Get data from a specific view and sort by date if applicable"""
    url = f"{server_url}/api/{api_version}/sites/{site_id}/views/{view_id}/data"
    headers = {"X-Tableau-Auth": auth_token}
    response = requests.get(url, headers=headers, verify=False)
    
    if response.status_code == 200:
        csv_data = StringIO(response.text)
        df = pd.read_csv(csv_data)
        return sort_dataframe_chronologically(df)
    else:
        raise Exception(f"Failed to get view data: {response.text}")

def initialize_tableau_connection():
    """Initialize connection to Tableau and fetch data"""
    import streamlit as st
    state = st.session_state.chat_state
    try:
        auth_token, site_id = sign_in(
            TABLEAU_CONFIG["tableau_server_url"], 
            TABLEAU_CONFIG["api_version"],
            TABLEAU_CONFIG["tableau_username"], 
            TABLEAU_CONFIG["tableau_password"],
            TABLEAU_CONFIG["site_id"]
        )
        
        workbook_id = get_workbook_id(
            TABLEAU_CONFIG["tableau_server_url"], 
            TABLEAU_CONFIG["api_version"],
            site_id, auth_token, WORKBOOK_NAME
        )
        
        available_views = get_workbook_views(
            TABLEAU_CONFIG["tableau_server_url"], 
            TABLEAU_CONFIG["api_version"],
            site_id, workbook_id, auth_token
        )
        
        raw_data_view = next((v for v in available_views if v['name'].lower() == 'raw_data'), None)
        raw_data = None
        
        if raw_data_view:
            df_raw = get_view_crosstab_data(
                TABLEAU_CONFIG["tableau_server_url"], 
                TABLEAU_CONFIG["api_version"],
                site_id, raw_data_view['id'], auth_token
            )
            raw_data = sort_dataframe_chronologically(df_raw)

        state.auth_token = auth_token
        state.site_id = site_id
        state.workbook_id = workbook_id
        state.available_views = available_views
        state.raw_data = raw_data
        
        return True
    except Exception as e:
        print(f"Failed to connect to Tableau: {str(e)}")
        return False

# ============================================================================
# DATA PROCESSING AND ANOMALY DETECTION
# ============================================================================

def find_matching_month(target_month, available_months):
    """Find matching month from available months"""
    if not target_month or not available_months:
        return None
    
    target_lower = str(target_month).lower().strip()
    
    # Direct match
    for month in available_months:
        if target_lower == str(month).lower().strip():
            return month
    
    # Month name mappings
    month_mappings = {
        'january': ['jan', '01'], 'february': ['feb', '02'], 'march': ['mar', '03'], 
        'april': ['apr', '04'], 'may': ['may', '05'], 'june': ['jun', '06'], 
        'july': ['jul', '07'], 'august': ['aug', '08'], 'september': ['sep', 'sept', '09'], 
        'october': ['oct', '10'], 'november': ['nov', '11'], 'december': ['dec', '12']
    }
    
    target_variants = []
    for month_name, variants in month_mappings.items():
        if target_lower in [month_name] + variants:
            target_variants.extend(variants + [month_name])
            break
    
    if target_variants:
        for month in available_months:
            month_str = str(month).lower().strip()
            for variant in target_variants:
                if variant in month_str:
                    return month
    
    # Partial match
    for month in available_months:
        month_str = str(month).lower().strip()
        if len(target_lower) >= 3 and len(month_str) >= 3 and (target_lower in month_str or month_str in target_lower):
            return month
    
    return None

def find_matching_months(target_months, available_months):
    """Find multiple matching months"""
    return [m for m in [find_matching_month(tm, available_months) for tm in target_months] if m]

def sort_dataframe_chronologically(df):
    """Sort DataFrame chronologically if date columns exist"""
    if df is None or df.empty:
        return df
    
    date_cols = [col for col in df.columns if any(k in col.lower() for k in ['date', 'time', 'month', 'year'])]
    if not date_cols:
        return df
    
    primary_date_col = date_cols[0]
    df_sorted = df.copy()
    
    try:
        df_sorted['_sort_key'] = pd.to_datetime(df_sorted[primary_date_col], errors='coerce')
        if not df_sorted['_sort_key'].isna().all():
            return df_sorted.sort_values('_sort_key').drop('_sort_key', axis=1).reset_index(drop=True)
    except Exception:
        pass
    
    return df

def detect_specific_anomalies(df, analysis_type="Spike", threshold=0.1):
    """Detect specific anomalies (spikes or dips) in the data"""
    if df is None or df.empty:
        return []
    
    # Find numeric columns
    numeric_cols = df.select_dtypes(include=['number']).columns.tolist()
    
    # Try to convert string columns to numeric
    for col in df.columns:
        if col not in numeric_cols and 'month' not in col.lower():
            try:
                cleaned = pd.to_numeric(
                    df[col].astype(str).str.replace(',', '', regex=False).str.strip(), 
                    errors='coerce'
                )
                if cleaned.notna().sum() / len(cleaned) > 0.5:
                    df[col] = cleaned
                    if col not in numeric_cols:
                        numeric_cols.append(col)
            except Exception:
                continue
    
    if not numeric_cols:
        return []
    
    # Find time context column
    date_cols = [c for c in df.columns if any(k in c.lower() for k in ['date', 'month', 'year'])]
    time_context_col = date_cols[0] if date_cols else df.select_dtypes(include=['object']).columns.tolist()[0]
    
    anomalies = []
    
    for value_col in numeric_cols:
        if len(df) > 1:
            df['pct_change'] = df[value_col].pct_change()
            
            if analysis_type == "Spike":
                found_anomalies = df[df['pct_change'] > threshold]
            else:  # Dip
                found_anomalies = df[df['pct_change'] < -threshold]
            
            for idx, row in found_anomalies.iterrows():
                time_context = str(row[time_context_col]) if time_context_col else f"Row {idx}"
                description = f"{time_context}: {row['pct_change']:.2%} {analysis_type.lower()} in {value_col} (Value: {row[value_col]})"
                
                anomalies.append({
                    'type': analysis_type,
                    'column': value_col,
                    'index': idx,
                    'value': row[value_col],
                    'change': row['pct_change'],
                    'time_context': time_context,
                    'description': description,
                    'row_data': row.to_dict()
                })
    
    return anomalies

# ============================================================================
# DYNAMIC ANALYSIS & LANGGRAPH SETUP
# ============================================================================

def detect_column_types(df: pd.DataFrame, exclude_columns: List[str] = ['month_year']) -> Dict[str, List[str]]:
    """Detect categorical and numerical columns"""
    categorical, numerical = [], []
    
    for col in df.columns:
        if col not in exclude_columns:
            if df[col].dtype == 'object' or (df[col].nunique() / len(df) < 0.1 and df[col].nunique() <= 20):
                categorical.append(col)
            elif pd.api.types.is_numeric_dtype(df[col]):
                numerical.append(col)
    
    return {'categorical': categorical, 'numerical': numerical}

def determine_analysis_strategy(df: pd.DataFrame, column_types: Dict[str, List[str]]) -> Dict:
    """Determine the best analysis strategy"""
    group_columns = sorted(
        [c for c in column_types['categorical'] if df[c].nunique() <= 50], 
        key=lambda x: df[x].nunique()
    )[:3]
    
    metric = column_types['numerical'][0] if column_types['numerical'] else df.columns[0]
    agg_func = "sum" if column_types['numerical'] else "count"
    
    return {
        'group_columns': group_columns,
        'agg_func': agg_func,
        'metric': metric
    }

def get_previous_months(target_month_str: str, count: int = 3) -> List[str]:
    """Get previous months based on target month"""
    months = [
        'January', 'February', 'March', 'April', 'May', 'June',
        'July', 'August', 'September', 'October', 'November', 'December'
    ]
    
    try:
        target_index = months.index(target_month_str.split(' ')[0])
        return months[max(0, target_index - count):target_index]
    except ValueError:
        return []

def setup_dynamic_analysis_state(df: pd.DataFrame, event_type: str, target_month_str: str, prev_months: List[str]) -> Dict:
    """Setup the analysis state"""
    column_types = detect_column_types(df)
    strategy = determine_analysis_strategy(df, column_types)
    
    return {
        "df": df,
        "metric": strategy['metric'],
        "current_month": target_month_str,
        "prev_months": prev_months,
        "group_columns": strategy['group_columns'],
        "agg_func": strategy['agg_func'],
        "user_question": f"Analyze the {event_type} in {target_month_str} vs previous months",
        "delta_df": pd.DataFrame(),
        "insight": "",
        "validation": "",
        "executive_summary": "",
        "qna_answer": ""
    }

def analyze_selected_anomaly():
    """Analyze the selected anomaly"""
    import streamlit as st
    state = st.session_state.chat_state
    
    if state.raw_data is None or state.selected_anomaly is None or state.analysis_type is None:
        return None
    
    try:
        target_month_str = state.selected_anomaly['time_context']
        prev_months = get_previous_months(target_month_str, count=3)
        
        initial_state = setup_dynamic_analysis_state(
            df=state.raw_data,
            event_type=state.analysis_type.lower(),
            target_month_str=target_month_str,
            prev_months=prev_months
        )
        
        return {'initial_state': initial_state}
    
    except Exception as e:
        print(f"Error during analysis setup: {str(e)}")
        return None

# ============================================================================
# LANGGRAPH AGENT FUNCTIONS
# ============================================================================

def enhanced_prompt_agent_tool(state):
    """Enhanced prompt agent tool"""
    event_type = 'dip' if 'dip' in state.get('user_question', '').lower() else 'spike'
    prompt = f"Analyze {event_type}s in '{state['metric']}' for {state['current_month']} vs avg of {state['prev_months']}. Group by {state['group_columns']}. Identify segments with significant changes, suggest root causes, and provide actionable insights."
    state['prompt'] = call_llm(prompt)
    state['agg_func'] = 'count' if any(w in state['prompt'].lower() for w in ['count', 'frequency']) else 'sum'
    return state

def df_agent_tool(state):
    """DataFrame processing agent tool"""
    df = state['df']
    selected_month = state['current_month']
    prev_months = state['prev_months']
    group_cols = state['group_columns']
    
    if 'month_year' not in df.columns:
        date_cols = [c for c in df.columns if any(k in c.lower() for k in ['date', 'month'])]
        if date_cols:
            df['month_year'] = df[date_cols[0]].astype(str)
        else:
            state['delta_df'] = pd.DataFrame()
            return state
    
    df['month_year'] = df['month_year'].astype(str).str.strip()
    available_months = sorted(df['month_year'].unique())
    
    actual_current_month = find_matching_month(selected_month, available_months) or (available_months[-1] if available_months else None)
    actual_prev_months = find_matching_months(prev_months, available_months)
    
    if not actual_prev_months and actual_current_month:
        current_idx = available_months.index(actual_current_month)
        actual_prev_months = available_months[:current_idx]
    
    curr = df[df['month_year'] == actual_current_month] if actual_current_month else pd.DataFrame()
    prev = df[df['month_year'].isin(actual_prev_months)] if actual_prev_months else pd.DataFrame()
    
    if prev.empty or curr.empty:
        state['delta_df'] = pd.DataFrame()
        return state
    
    valid_group_cols = [col for col in group_cols if col in df.columns]
    if not valid_group_cols:
        valid_group_cols = [c for c in df.select_dtypes(include=['object']).columns if c != 'month_year'][:1]
    
    if not valid_group_cols:
        df['dummy_group'] = 'All'
        valid_group_cols = ['dummy_group']
    
    try:
        prev_agg = prev.groupby(valid_group_cols).size().div(len(actual_prev_months)).reset_index(name='Prev_Count')
        curr_agg = curr.groupby(valid_group_cols).size().reset_index(name='Current_Count')
        merged = pd.merge(prev_agg, curr_agg, on=valid_group_cols, how='outer').fillna(0)
        merged['Delta'] = merged['Current_Count'] - merged['Prev_Count']
        merged['Pct_Change'] = ((merged['Current_Count'] - merged['Prev_Count']) / merged['Prev_Count'].replace(0, np.nan) * 100).round(2)
        
        state['delta_df'] = merged[valid_group_cols + ['Prev_Count', 'Current_Count', 'Delta', 'Pct_Change']]
    except Exception as e:
        print(f"Error in df_agent_tool: {e}")
        state['delta_df'] = pd.DataFrame()
    
    return state

def insight_agent_tool(state):
    """Insight generation agent tool"""
    if state['delta_df'].empty:
        state['insight'] = "Not enough data for insights."
        return state
    
    event_type = 'dip' if 'dip' in state.get('user_question', '').lower() else 'spike'
    prompt = f"Data:\n{state['delta_df'].to_markdown()}\nWhich segments saw significant {event_type}s? Explain key findings."
    state['insight'] = call_llm(prompt)
    return state

def validator_agent_tool(state):
    """Validation agent tool"""
    state['validation'] = call_llm(f"Is this insight clear and data-backed? '{state['insight']}'. Reply PASS or FAIL with a brief reason.")
    return state

def rewrite_agent_tool(state):
    """Rewrite agent tool for executive summary"""
    state['executive_summary'] = call_llm(f"Rewrite for executives with action points: '{state['insight']}'")
    return state

def qna_agent_tool(state):
    """Q&A agent tool"""
    answer = call_llm(f"User Q: '{state['user_question']}'\nInsight: '{state['insight']}'\nData:\n{state['delta_df'].to_markdown()}\nAnswer with supporting data.")
    state['qna_answer'] = answer
    return state

def setup_analysis_graph():
    """Setup the LangGraph analysis workflow"""
    graph_builder = StateGraph(AnalysisState)
    
    nodes = ["PromptAgent", "DfAgent", "InsightAgent", "ValidatorAgent", "RewriteAgent", "QnAAgent"]
    tools = [enhanced_prompt_agent_tool, df_agent_tool, insight_agent_tool, validator_agent_tool, rewrite_agent_tool, qna_agent_tool]
    
    for i, (node, tool) in enumerate(zip(nodes, tools)):
        graph_builder.add_node(node, tool)
        if i > 0:
            graph_builder.add_edge(nodes[i-1], node)
    
    graph_builder.add_edge("QnAAgent", END)
    graph_builder.set_entry_point("PromptAgent")
    
    return graph_builder.compile()

def run_langgraph_analysis():
    """Run the complete LangGraph analysis"""
    import streamlit as st
    
    analysis_setup = analyze_selected_anomaly()
    if analysis_setup is None:
        return None
    
    initial_state = analysis_setup['initial_state']
    
    try:
        with st.spinner("AI is analyzing the data... This may take a moment."):
            graph = setup_analysis_graph()
            final_state = graph.invoke(initial_state)
        
        st.success("✅ AI Analysis Complete!")
        return final_state
    
    except Exception as e:
        st.error(f"❌ LangGraph Analysis Error: {str(e)}")
        return None