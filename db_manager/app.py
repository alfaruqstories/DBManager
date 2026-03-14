#!/usr/bin/env python3
"""
DB Manager - Universal Database Management
Phase 1: Multi-DB Support with Auto-Detection
"""

import sys
import os
import json

# Add project root to path
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import streamlit as st
import subprocess
from datetime import datetime

# Import database modules
from db_manager.db import ConnectionFactory, DatabaseDetector, ALL_DATABASES, SUPPORTED_DATABASES

# Page config
st.set_page_config(page_title="DB Manager", page_icon="🗄️", layout="wide")

APP_NAME = "DB Manager"
BASE_DIR = os.path.expanduser("~/DBManagerData")
os.makedirs(f"{BASE_DIR}/Backups", exist_ok=True)
os.makedirs(f"{BASE_DIR}/Exports", exist_ok=True)
os.makedirs(f"{BASE_DIR}/Connections", exist_ok=True)

# CSS
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&display=swap');
    :root {
        --bg-primary: #0d0d0d; --bg-secondary: #141414; --bg-tertiary: #1a1a1a;
        --accent: #6366f1; --text-primary: #ffffff; --text-secondary: #a1a1aa;
        --text-muted: #71717a; --border: #2a2a2a; --success: #10b981; --radius: 8px;
    }
    * { font-family: 'Inter', sans-serif !important; }
    .stApp { background: var(--bg-primary) !important; }
    #MainMenu, footer, header {visibility: hidden !important}
    section[data-testid="stSidebar"] { background: var(--bg-secondary) !important; border-right: 1px solid var(--border); width: 280px !important; }
    .top-bar { background: var(--bg-secondary); border-bottom: 1px solid var(--border); padding: 12px 20px; display: flex; gap: 12px; }
    .query-input { flex: 1; background: var(--bg-tertiary); border: 1px solid var(--border); border-radius: var(--radius); padding: 10px 16px; color: var(--text-primary); }
    .tab-nav { display: flex; gap: 4px; padding: 0 20px; background: var(--bg-secondary); border-bottom: 1px solid var(--border); }
    .tab-btn { background: transparent; border: none; color: var(--text-muted); padding: 12px 20px; cursor: pointer; font-weight: 500; border-bottom: 2px solid transparent; }
    .tab-btn:hover { color: var(--text-primary); }
    .tab-btn.active { color: var(--text-primary); border-bottom-color: var(--accent); }
    .stButton > button { border-radius: 6px !important; font-weight: 500 !important; }
    .stTextInput > div > div > input { background: var(--bg-tertiary) !important; border: 1px solid var(--border) !important; color: var(--text-primary) !important; }
    .stSelectbox > div > div { background: var(--bg-tertiary) !important; border: 1px solid var(--border) !important; color: var(--text-primary) !important; }
    h1, h2, h3 { color: var(--text-primary) !important; }
    .text-muted { color: var(--text-muted) !important; }
    .center-content { display: flex; flex-direction: column; align-items: center; justify-content: center; min-height: 70vh; text-align: center; }
    .welcome-title { font-size: 4rem; margin-bottom: 16px; }
    .db-card { background: var(--bg-tertiary); border: 1px solid var(--border); border-radius: var(--radius); padding: 16px; margin: 8px 0; cursor: pointer; }
    .db-card:hover { border-color: var(--accent); }
    .db-icon { font-size: 2rem; margin-right: 12px; }
    .detected-badge { background: var(--success); color: white; padding: 2px 8px; border-radius: 4px; font-size: 11px; margin-left: 8px; }
    .modal-overlay { position: fixed; top: 0; left: 0; right: 0; bottom: 0; background: rgba(0,0,0,0.8); display: flex; align-items: center; justify-content: center; z-index: 1000; }
    .modal-content { background: var(--bg-secondary); border: 1px solid var(--border); border-radius: var(--radius); padding: 24px; max-width: 500px; width: 90%; max-height: 80vh; overflow-y: auto; }
</style>
""", unsafe_allow_html=True)

# Session state
if 'connections' not in st.session_state: st.session_state.connections = []
if 'active_conn' not in st.session_state: st.session_state.active_conn = None
if 'active_tab' not in st.session_state: st.session_state.active_tab = "connect"
if 'detected_dbs' not in st.session_state: st.session_state.detected_dbs = []
if 'scan_done' not in st.session_state: st.session_state.scan_done = False

# Load connections
conn_file = f"{BASE_DIR}/Connections/connections.json"
if os.path.exists(conn_file):
    with open(conn_file, 'r') as f: st.session_state.connections = json.load(f)

def save_connections():
    with open(conn_file, 'w') as f: json.dump(st.session_state.connections, f, indent=2)

def test_connection(conn_data):
    try:
        conn = ConnectionFactory.create_connection(conn_data['type'], conn_data['uri'])
        success, error = conn.test_connection()
        conn.disconnect()
        return success, error
    except Exception as e:
        return False, str(e)

def get_databases(conn_data):
    try:
        conn = ConnectionFactory.create_connection(conn_data['type'], conn_data['uri'])
        conn.connect()
        dbs = conn.list_databases()
        conn.disconnect()
        return dbs
    except:
        return []

# ==================== AUTO-DETECTION ====================
@st.dialog("We found databases!")
def detected_modal():
    st.markdown("### 🔍 Auto-Detected Databases")
    st.markdown("We scanned your local machine and found these databases:")
    
    detected = st.session_state.detected_dbs
    
    if not detected:
        st.info("No databases detected locally. You can still connect manually.")
    else:
        for db in detected:
            col1, col2 = st.columns([1, 1])
            with col1:
                st.markdown(f"**{db['icon']} {db['name']}**")
                if db.get('databases'):
                    st.markdown(f"  - {', '.join(db['databases'][:3])}")
            with col2:
                if st.button(f"Connect", key=f"detected_{db['type']}"):
                    # Add to connections
                    new_conn = {
                        "id": datetime.now().strftime("%Y%m%d%H%M%S"),
                        "name": db['name'],
                        "type": db['type'],
                        "uri": db['uri']
                    }
                    st.session_state.connections.append(new_conn)
                    save_connections()
                    st.session_state.active_conn = new_conn
                    st.rerun()
    
    if st.button("Connect Manually"):
        st.session_state.scan_done = True
        st.rerun()

# ==================== WELCOME / SCAN ====================
if not st.session_state.connections and not st.session_state.scan_done:
    # Run auto-detection
    with st.spinner("Scanning for local databases..."):
        try:
            detected = DatabaseDetector.scan_local()
            st.session_state.detected_dbs = detected
        except:
            st.session_state.detected_dbs = []
    
    # Show modal if databases found
    if st.session_state.detected_dbs:
        detected_modal()
    
    # Welcome screen
    st.markdown("""
    <div class="center-content">
        <div class="welcome-title">🗄️</div>
        <h1>DB Manager</h1>
        <p class="text-muted">Connect to any database</p>
    </div>
    """, unsafe_allow_html=True)
    
    col1, col2, col3 = st.columns([2, 1, 2])
    with col2:
        if st.button("Connect Database", type="primary", use_container_width=True):
            st.session_state.scan_done = True
            st.rerun()
        
        # Show detected
        if st.session_state.detected_dbs:
            st.markdown("---")
            st.markdown("**Detected:**")
            for db in st.session_state.detected_dbs:
                st.text(f"{db['icon']} {db['name']}")
    
    st.stop()

# ==================== SIDEBAR ====================
with st.sidebar:
    st.markdown("### 🗄️ DB Manager")
    
    # Connections
    st.markdown("**connections**")
    for c in st.session_state.connections:
        is_active = st.session_state.active_conn and st.session_state.active_conn['id'] == c['id']
        bg = "background: rgba(99, 102, 241, 0.15);" if is_active else ""
        
        if st.button(f"{'🔗' if is_active else '○'} {c['name']}", key=f"conn_{c['id']}", use_container_width=True):
            st.session_state.active_conn = c
            st.rerun()
    
    # Add button
    if st.button("➕ Add Connection", use_container_width=True):
        st.session_state.scan_done = True
        st.session_state.show_add = True
        st.rerun()

# ==================== CONNECTION FORM ====================
if st.session_state.get('show_add'):
    @st.dialog("Add Connection")
    def add_connection_dialog():
        st.markdown("### Connect to a Database")
        
        # Database type selector
        db_type = st.selectbox(
            "Database Type",
            options=[d['id'] for d in ALL_DATABASES],
            format_func=lambda x: next((f"{d['icon']} {d['name']}" for d in ALL_DATABASES if d['id'] == x), x)
        )
        
        # Connection URI
        connection_uri = st.text_input("Connection String / URI", placeholder="mongodb+srv://...")
        
        # Custom fields based on type
        if db_type == 'mongodb':
            st.caption("Example: mongodb+srv://cluster.mongodb.net/database")
        elif db_type == 'postgresql':
            st.caption("Example: postgresql://user:pass@localhost:5432/mydb")
        elif db_type == 'mysql':
            st.caption("Example: mysql://user:pass@localhost:3306/mydb")
        elif db_type == 'sqlite':
            st.caption("Example: /path/to/database.db")
        
        col1, col2 = st.columns(2)
        with col1:
            if st.button("Cancel"):
                st.session_state.show_add = False
                st.rerun()
        with col2:
            if st.button("Connect", type="primary"):
                if connection_uri:
                    # Test first
                    test_conn = {"type": db_type, "uri": connection_uri}
                    success, error = test_connection(test_conn)
                    
                    if success:
                        new_conn = {
                            "id": datetime.now().strftime("%Y%m%d%H%M%S"),
                            "name": st.text_input("Connection Name", placeholder="My Database"),
                            "type": db_type,
                            "uri": connection_uri
                        }
                        if new_conn['name']:
                            st.session_state.connections.append(new_conn)
                            save_connections()
                            st.session_state.active_conn = new_conn
                            st.session_state.show_add = False
                            st.rerun()
                    else:
                        st.error(f"Connection failed: {error}")
                else:
                    st.error("Please enter a connection string")
    
    add_connection_dialog()

# ==================== MAIN UI ====================
if not st.session_state.active_conn:
    st.markdown("""
    <div class="center-content">
        <p class="text-muted">Select or add a connection to get started</p>
    </div>
    """, unsafe_allow_html=True)
    st.stop()

conn = st.session_state.active_conn

# Top bar
st.markdown(f"""
<div class="top-bar">
    <input type="text" class="query-input" placeholder="Type a query or filter... (Ctrl+K)" />
    <span style="color: var(--text-muted);">{conn['name']}</span>
    <span style="background: var(--accent); padding: 4px 8px; border-radius: 4px; font-size: 11px;">{conn['type']}</span>
</div>
""", unsafe_allow_html=True)

# Tabs
tabs = ["Connect", "Browse", "Query", "Backup"]
tab_cols = st.columns(len(tabs))
for i, tab in enumerate(tabs):
    with tab_cols[i]:
        is_active = st.session_state.active_tab == tab.lower()
        if st.button(tab, key=f"tab_{tab}", type="primary" if is_active else "secondary"):
            st.session_state.active_tab = tab.lower()
            st.rerun()

# Tab content
if st.session_state.active_tab == "connect":
    st.markdown("### Connection Details")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown(f"**Name:** {conn['name']}")
        st.markdown(f"**Type:** {conn['type']}")
    with col2:
        if st.button("Test Connection"):
            success, error = test_connection(conn)
            if success:
                st.success("✅ Connected!")
            else:
                st.error(f"❌ {error}")

elif st.session_state.active_tab == "browse":
    st.markdown("### Browse Data")
    dbs = get_databases(conn)
    
    col1, col2 = st.columns(2)
    with col1:
        selected_db = st.selectbox("Database", dbs)
    
    if selected_db:
        try:
            connection = ConnectionFactory.create_connection(conn['type'], conn['uri'])
            connection.connect()
            colls = connection.list_collections(selected_db)
            connection.disconnect()
            
            with col2:
                selected_coll = st.selectbox("Collection/Table", colls)
            
            if selected_coll:
                limit = st.slider("Documents", 1, 50, 10)
                
                connection = ConnectionFactory.create_connection(conn['type'], conn['uri'])
                connection.connect()
                docs = connection.execute_query(f'{{"collection": "{selected_coll}", "limit": {limit}}}') if conn['type'] == 'mongodb' else connection.execute_query(f"SELECT * FROM {selected_coll} LIMIT {limit}")
                connection.disconnect()
                
                for i, doc in enumerate(docs):
                    with st.expander(f"Document {i+1}"):
                        st.json(doc)
        except Exception as e:
            st.error(f"Error: {e}")

elif st.session_state.active_tab == "query":
    st.markdown("### Query")
    query = st.text_area("Enter query", height=200)
    if st.button("Run Query", type="primary"):
        if query:
            try:
                connection = ConnectionFactory.create_connection(conn['type'], conn['uri'])
                connection.connect()
                results = connection.execute_query(query)
                connection.disconnect()
                
                st.success(f"Found {len(results)} results")
                for r in results[:10]:
                    st.json(r)
            except Exception as e:
                st.error(f"Error: {e}")

elif st.session_state.active_tab == "backup":
    st.markdown("### Backup")
    if st.button("💾 Backup Now", type="primary"):
        st.success("Backup feature coming soon!")

st.markdown("---")
st.caption(f"DB Manager • {conn['name']}")
