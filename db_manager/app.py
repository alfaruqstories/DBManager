#!/usr/bin/env python3
"""
DB Manager - Universal Database Management
Simple working version
"""

import sys
import os
import json
from datetime import datetime

# Add project root to path
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import streamlit as st

# Import database modules
from db_manager.db import ConnectionFactory, DatabaseDetector, ALL_DATABASES

# Page config
st.set_page_config(page_title="DB Manager", page_icon="🗄️", layout="wide")

APP_NAME = "DB Manager"
BASE_DIR = os.path.expanduser("~/DBManagerData")
os.makedirs(f"{BASE_DIR}/Backups", exist_ok=True)
os.makedirs(f"{BASE_DIR}/Connections", exist_ok=True)

# Simple CSS
st.markdown("""
<style>
    :root {
        --bg-primary: #0d0d0d;
        --bg-secondary: #141414;
        --bg-tertiary: #1a1a1a;
        --accent: #6366f1;
        --text-primary: #ffffff;
        --text-muted: #71717a;
        --border: #2a2a2a;
        --success: #10b981;
    }
    .stApp { background: var(--bg-primary); }
    #MainMenu, footer, header {visibility: hidden}
    section[data-testid="stSidebar"] { background: var(--bg-secondary); border-right: 1px solid var(--border); width: 280px; }
    h1, h2, h3 { color: var(--text-primary); }
    .stButton > button { border-radius: 6px; }
    .stTextInput > div > div > input { background: var(--bg-tertiary); border: 1px solid var(--border); color: var(--text-primary); }
    .stSelectbox > div > div { background: var(--bg-tertiary); border: 1px solid var(--border); color: var(--text-primary); }
    .center-content { display: flex; flex-direction: column; align-items: center; justify-content: center; min-height: 70vh; text-align: center; }
    .welcome-title { font-size: 4rem; margin-bottom: 16px; }
    .db-card { background: var(--bg-tertiary); border: 1px solid var(--border); border-radius: 8px; padding: 16px; margin: 8px 0; }
    .db-card:hover { border-color: var(--accent); }
</style>
""", unsafe_allow_html=True)

# Session state
if 'connections' not in st.session_state:
    st.session_state.connections = []
if 'active_conn' not in st.session_state:
    st.session_state.active_conn = None
if 'show_add' not in st.session_state:
    st.session_state.show_add = False
if 'detected_dbs' not in st.session_state:
    st.session_state.detected_dbs = []

# Load connections
conn_file = f"{BASE_DIR}/Connections/connections.json"
if os.path.exists(conn_file):
    with open(conn_file, 'r') as f:
        loaded = json.load(f)
        if loaded:
            st.session_state.connections = loaded
            # Auto-select first connection if none selected
            if not st.session_state.active_conn and loaded:
                st.session_state.active_conn = loaded[0]

def save_connections():
    with open(conn_file, 'w') as f:
        json.dump(st.session_state.connections, f, indent=2)

def test_connection(conn_data):
    try:
        conn = ConnectionFactory.create_connection(conn_data['type'], conn_data['uri'])
        success, error = conn.test_connection()
        conn.disconnect()
        return success, error
    except Exception as e:
        return False, str(e)

def get_databases_list(conn_data):
    try:
        conn = ConnectionFactory.create_connection(conn_data['type'], conn_data['uri'])
        conn.connect()
        dbs = conn.list_databases()
        conn.disconnect()
        return dbs
    except:
        return []

# ==================== WELCOME SCREEN ====================
if not st.session_state.connections:
    st.markdown("""
    <div class="center-content">
        <div class="welcome-title">🗄️</div>
        <h1>DB Manager</h1>
        <p style="color: var(--text-muted);">Connect to any database</p>
    </div>
    """, unsafe_allow_html=True)
    
    # Auto-detect
    with st.spinner("Scanning for databases..."):
        try:
            detected = DatabaseDetector.scan_local()
            st.session_state.detected_dbs = detected
        except:
            detected = []
    
    if detected:
        st.markdown("### 🔍 Found Databases")
        for db in detected:
            col1, col2 = st.columns([3, 1])
            with col1:
                st.markdown(f"**{db.get('name', db.get('type', 'Unknown'))}**")
            with col2:
                if st.button(f"Connect", key=f"detect_{db.get('type')}"):
                    new_conn = {
                        "id": datetime.now().strftime("%Y%m%d%H%M%S"),
                        "name": db.get('name', db.get('type', 'Local DB')),
                        "type": db.get('type', 'mongodb'),
                        "uri": db.get('uri', '')
                    }
                    st.session_state.connections.append(new_conn)
                    save_connections()
                    st.session_state.active_conn = new_conn
                    st.rerun()
    
    st.markdown("---")
    
    if st.button("➕ Add Connection", type="primary"):
        st.session_state.show_add = True
        st.rerun()
    
    if st.session_state.show_add:
        st.markdown("### Add Connection")
        
        # Database type
        db_type = st.selectbox(
            "Database Type",
            options=[d['id'] for d in ALL_DATABASES],
            format_func=lambda x: next((f"{d.get('icon', '')} {d.get('name', x)}" for d in ALL_DATABASES if d['id'] == x), x)
        )
        
        # Connection string
        uri = st.text_input("Connection String", placeholder="mongodb+srv://...")
        
        name = st.text_input("Connection Name", placeholder="My Database")
        
        col1, col2 = st.columns(2)
        with col1:
            if st.button("Cancel"):
                st.session_state.show_add = False
                st.rerun()
        with col2:
            if st.button("Connect", type="primary"):
                if uri and name:
                    test = {"type": db_type, "uri": uri}
                    success, error = test_connection(test)
                    
                    if success:
                        new_conn = {
                            "id": datetime.now().strftime("%Y%m%d%H%M%S"),
                            "name": name,
                            "type": db_type,
                            "uri": uri
                        }
                        st.session_state.connections.append(new_conn)
                        save_connections()
                        st.session_state.active_conn = new_conn
                        st.session_state.show_add = False
                        st.rerun()
                    else:
                        st.error(f"Connection failed: {error}")
                else:
                    st.error("Please fill in all fields")
    
    st.stop()

# ==================== SIDEBAR ====================
with st.sidebar:
    st.markdown("### 🗄️ DB Manager")
    
    for c in st.session_state.connections:
        is_active = st.session_state.active_conn and st.session_state.active_conn['id'] == c['id']
        marker = "🔗" if is_active else "○"
        
        if st.button(f"{marker} {c['name']}", key=f"conn_{c['id']}", use_container_width=True):
            st.session_state.active_conn = c
            st.rerun()
    
    st.markdown("---")
    
    if st.button("➕ Add", use_container_width=True):
        st.session_state.show_add = True
        st.rerun()

# ==================== MAIN ====================
if not st.session_state.active_conn:
    st.markdown("""
    <div class="center-content">
        <p style="color: var(--text-muted);">Select a connection</p>
    </div>
    """, unsafe_allow_html=True)
    st.stop()

conn = st.session_state.active_conn

# Header
conn_type = conn.get('type', '').lower()
st.markdown(f"### 🔗 {conn['name']}")
st.caption(f"Type: {conn_type}")

# Test connection
if st.button("Test Connection"):
    # Normalize type to lowercase
    conn_type = conn.get('type', '').lower()
    test_conn = {"type": conn_type, "uri": conn.get('uri', '')}
    success, error = test_connection(test_conn)
    if success:
        st.success("✅ Connected!")
    else:
        st.error(f"❌ {error}")

st.markdown("---")

# Browse
st.markdown("### Browse")

dbs = get_databases_list(conn)

if dbs:
    selected_db = st.selectbox("Database", dbs)
    
    if selected_db:
        try:
            connection = ConnectionFactory.create_connection(conn['type'], conn['uri'])
            connection.connect()
            colls = connection.list_collections(selected_db)
            connection.disconnect()
            
            selected_coll = st.selectbox("Collection/Table", colls)
            
            if selected_coll:
                limit = st.slider("Rows", 1, 50, 10)
                
                connection = ConnectionFactory.create_connection(conn['type'], conn['uri'])
                connection.connect()
                
                if conn['type'] == 'mongodb':
                    docs = connection.execute_query(f'{{"collection": "{selected_coll}", "limit": {limit}}}')
                else:
                    docs = connection.execute_query(f"SELECT * FROM {selected_coll} LIMIT {limit}")
                
                connection.disconnect()
                
                st.success(f"Found {len(docs)} documents")
                
                for i, doc in enumerate(docs):
                    with st.expander(f"Document {i+1}"):
                        st.json(doc)
        except Exception as e:
            st.error(f"Error: {e}")
else:
    st.info("No databases found or connection failed")

st.markdown("---")
st.caption(f"DB Manager • {conn['name']}")
