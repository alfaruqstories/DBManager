#!/usr/bin/env python3
"""
DB Manager - Universal Database Management
With nested sidebar and tabs
"""

import sys
import os
import json
from datetime import datetime

project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

import streamlit as st

from db_manager.db import ConnectionFactory, DatabaseDetector, ALL_DATABASES

st.set_page_config(page_title="DB Manager", page_icon="🗄️", layout="wide")

APP_NAME = "DB Manager"
BASE_DIR = os.path.expanduser("~/DBManagerData")
os.makedirs(f"{BASE_DIR}/Backups", exist_ok=True)
os.makedirs(f"{BASE_DIR}/Connections", exist_ok=True)

st.markdown("""
<style>
    :root {
        --bg-primary: #0d0d0d;
        --bg-secondary: #141414;
        --bg-tertiary: #1a1a1a;
        --accent: #6366f1;
        --accent-hover: #818cf8;
        --text-primary: #ffffff;
        --text-muted: #71717a;
        --border: #2a2a2a;
        --success: #10b981;
        --error: #ef4444;
    }
    .stApp { background: var(--bg-primary); }
    #MainMenu, footer, header {visibility: hidden}
    section[data-testid="stSidebar"] { background: var(--bg-secondary); border-right: 1px solid var(--border); width: 300px; }
    h1, h2, h3, h4 { color: var(--text-primary); }
    .stButton > button { border-radius: 6px; }
    .stTextInput > div > div > input, .stSelectbox > div > div { 
        background: var(--bg-tertiary); border: 1px solid var(--border); color: var(--text-primary); 
    }
    .center-content { display: flex; flex-direction: column; align-items: center; justify-content: center; min-height: 70vh; text-align: center; }
    .welcome-title { font-size: 4rem; margin-bottom: 16px; }
    
    /* Nested sidebar items */
    .conn-item { padding: 8px 12px; margin: 4px 0; border-radius: 6px; cursor: pointer; }
    .conn-item:hover { background: var(--bg-tertiary); }
    .conn-item.active { background: var(--accent); color: white; }
    .db-item { padding: 6px 24px; margin: 2px 0; font-size: 0.9em; color: var(--text-muted); cursor: pointer; }
    .db-item:hover { color: var(--text-primary); }
    .db-item.active { color: var(--accent); }
    .coll-item { padding: 4px 36px; font-size: 0.85em; color: var(--text-muted); cursor: pointer; }
    .coll-item:hover { color: var(--text-primary); }
    .coll-item.active { color: var(--success); }
    
    /* Tabs */
    .tab-container { display: flex; gap: 8px; margin-bottom: 24px; }
    .tab-btn { 
        padding: 10px 20px; border: none; background: var(--bg-tertiary); color: var(--text-muted); 
        border-radius: 6px; cursor: pointer; font-size: 14px; transition: all 0.2s;
    }
    .tab-btn:hover { background: var(--bg-secondary); color: var(--text-primary); }
    .tab-btn.active { background: var(--accent); color: white; }
    
    /* Cards */
    .db-card { background: var(--bg-tertiary); border: 1px solid var(--border); border-radius: 8px; padding: 16px; margin: 8px 0; }
    .db-card:hover { border-color: var(--accent); }
    
    /* Status */
    .status-connected { color: var(--success); }
    .status-disconnected { color: var(--error); }
</style>
""", unsafe_allow_html=True)

if 'connections' not in st.session_state:
    st.session_state.connections = []
if 'active_conn' not in st.session_state:
    st.session_state.active_conn = None
if 'selected_db' not in st.session_state:
    st.session_state.selected_db = None
if 'selected_coll' not in st.session_state:
    st.session_state.selected_coll = None
if 'show_add' not in st.session_state:
    st.session_state.show_add = False
if 'active_tab' not in st.session_state:
    st.session_state.active_tab = "Connect"
if 'detected_dbs' not in st.session_state:
    st.session_state.detected_dbs = []

conn_file = f"{BASE_DIR}/Connections/connections.json"
if os.path.exists(conn_file):
    with open(conn_file, 'r') as f:
        loaded = json.load(f)
        if loaded:
            st.session_state.connections = loaded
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

def get_collections_list(conn_data, db_name):
    try:
        conn = ConnectionFactory.create_connection(conn_data['type'], conn_data['uri'])
        conn.connect()
        colls = conn.list_collections(db_name)
        conn.disconnect()
        return colls
    except:
        return []

def get_connection_status(conn_data):
    try:
        conn = ConnectionFactory.create_connection(conn_data['type'], conn_data['uri'])
        success, error = conn.test_connection()
        conn.disconnect()
        return success, error
    except Exception as e:
        return False, str(e)

if not st.session_state.connections:
    st.markdown("""
    <div class="center-content">
        <div class="welcome-title">🗄️</div>
        <h1>DB Manager</h1>
        <p style="color: var(--text-muted);">Connect to any database</p>
    </div>
    """, unsafe_allow_html=True)
    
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
        
        db_type = st.selectbox(
            "Database Type",
            options=[d['id'] for d in ALL_DATABASES],
            format_func=lambda x: next((f"{d.get('icon', '')} {d.get('name', x)}" for d in ALL_DATABASES if d['id'] == x), x)
        )
        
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
    
    # Connections section
    st.markdown("#### 📂 Connections")
    
    for c in st.session_state.connections:
        is_active_conn = st.session_state.active_conn and st.session_state.active_conn['id'] == c['id']
        
        # Connection header
        if st.button(
            f"{'🔗' if is_active_conn else '○'} {c['name']}", 
            key=f"conn_{c['id']}", 
            use_container_width=True,
            type="primary" if is_active_conn else "secondary"
        ):
            st.session_state.active_conn = c
            st.session_state.selected_db = None
            st.session_state.selected_coll = None
            st.rerun()
        
        # Show databases for active connection
        if is_active_conn:
            dbs = get_databases_list(c)
            for db in dbs:
                is_active_db = st.session_state.selected_db == db
                if st.button(
                    f"  📁 {db}",
                    key=f"db_{c['id']}_{db}",
                    use_container_width=True,
                    type="primary" if is_active_db else "secondary"
                ):
                    st.session_state.selected_db = db
                    st.session_state.selected_coll = None
                    st.rerun()
                
                # Show collections for active database
                if is_active_db:
                    colls = get_collections_list(c, db)
                    for coll in colls:
                        is_active_coll = st.session_state.selected_coll == coll
                        if st.button(
                            f"    📄 {coll}",
                            key=f"coll_{c['id']}_{db}_{coll}",
                            use_container_width=True,
                            type="primary" if is_active_coll else "secondary"
                        ):
                            st.session_state.selected_coll = coll
                            st.rerun()
    
    st.markdown("---")
    
    if st.button("➕ Add Connection", use_container_width=True):
        st.session_state.show_add = True
        st.rerun()

# ==================== MAIN AREA ====================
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
conn_status, conn_error = get_connection_status(conn)

st.markdown(f"### 🔗 {conn['name']}")
status_icon = "✅" if conn_status else "❌"
st.caption(f"{status_icon} {conn_type.upper()} | {'Connected' if conn_status else 'Disconnected'}")

# Tabs
tabs = ["Connect", "Visualize", "Table", "Backup"]
tab_cols = st.columns(len(tabs))

for i, tab in enumerate(tabs):
    if tab_cols[i].button(
        tab, 
        key=f"tab_{tab}",
        type="primary" if st.session_state.active_tab == tab else "secondary"
    ):
        st.session_state.active_tab = tab
        st.rerun()

st.markdown("---")

# ==================== TAB CONTENT ====================
active_tab = st.session_state.active_tab

if active_tab == "Connect":
    st.markdown("### Connection Details")
    
    col1, col2 = st.columns(2)
    with col1:
        st.markdown(f"**Name:** {conn['name']}")
        st.markdown(f"**Type:** {conn_type.upper()}")
    with col2:
        st.markdown(f"**URI:** `{conn['uri'][:50]}...`" if len(conn.get('uri', '')) > 50 else f"**URI:** `{conn.get('uri', '')}`")
    
    if st.button("Test Connection", type="primary"):
        with st.spinner("Testing..."):
            success, error = test_connection(conn)
            if success:
                st.success("✅ Connection successful!")
            else:
                st.error(f"❌ {error}")
    
    st.markdown("---")
    
    # Add new connection form
    if st.session_state.show_add:
        st.markdown("### Add New Connection")
        
        new_type = st.selectbox(
            "Database Type",
            options=[d['id'] for d in ALL_DATABASES],
            format_func=lambda x: next((f"{d.get('icon', '')} {d.get('name', x)}" for d in ALL_DATABASES if d['id'] == x), x),
            key="new_conn_type"
        )
        
        new_uri = st.text_input("Connection String", placeholder="mongodb+srv://...", key="new_conn_uri")
        new_name = st.text_input("Name", placeholder="My Database", key="new_conn_name")
        
        c1, c2 = st.columns(2)
        with c1:
            if st.button("Cancel"):
                st.session_state.show_add = False
                st.rerun()
        with c2:
            if st.button("Save & Connect", type="primary"):
                if new_uri and new_name:
                    success, error = test_connection({"type": new_type, "uri": new_uri})
                    if success:
                        new_conn = {
                            "id": datetime.now().strftime("%Y%m%d%H%M%S"),
                            "name": new_name,
                            "type": new_type,
                            "uri": new_uri
                        }
                        st.session_state.connections.append(new_conn)
                        save_connections()
                        st.session_state.active_conn = new_conn
                        st.session_state.show_add = False
                        st.rerun()
                    else:
                        st.error(f"Connection failed: {error}")
                else:
                    st.error("Please fill all fields")
    else:
        if st.button("➕ Add Connection"):
            st.session_state.show_add = True
            st.rerun()

elif active_tab == "Visualize":
    st.markdown("### Visualize Data")
    
    if not st.session_state.selected_db:
        st.info("Select a database from the sidebar to visualize")
    elif not st.session_state.selected_coll:
        st.info("Select a collection/table to visualize")
    else:
        try:
            connection = ConnectionFactory.create_connection(conn['type'], conn['uri'])
            connection.connect()
            
            if conn['type'] == 'mongodb':
                docs = list(connection.client[st.session_state.selected_db][st.session_state.selected_coll].find().limit(100))
            else:
                docs = connection.execute_query(f"SELECT * FROM {st.session_state.selected_coll} LIMIT 100")
            
            connection.disconnect()
            
            if docs:
                st.success(f"Showing {len(docs)} documents")
                
                # Simple table view
                st.dataframe(docs, use_container_width=True)
                
                # JSON view
                with st.expander("View as JSON"):
                    st.json(docs[:5])
            else:
                st.warning("No documents found")
        except Exception as e:
            st.error(f"Error: {e}")

elif active_tab == "Table":
    st.markdown("### Table Browser")
    
    if not st.session_state.selected_db:
        st.info("Select a database from the sidebar")
    elif not st.session_state.selected_coll:
        st.info("Select a collection/table to browse")
    else:
        col1, col2, col3 = st.columns([1, 1, 1])
        with col1:
            limit = st.slider("Rows", 1, 100, 10)
        with col2:
            offset = st.number_input("Offset", 0, 1000, 0)
        
        try:
            connection = ConnectionFactory.create_connection(conn['type'], conn['uri'])
            connection.connect()
            
            if conn['type'] == 'mongodb':
                query_json = json.dumps({
                    "collection": st.session_state.selected_coll,
                    "database": st.session_state.selected_db,
                    "limit": limit
                })
                docs = connection.execute_query(query_json)
            else:
                docs = connection.execute_query(f"SELECT * FROM {st.session_state.selected_coll} LIMIT {limit} OFFSET {offset}")
            
            connection.disconnect()
            
            st.success(f"Found {len(docs)} documents")
            
            for i, doc in enumerate(docs):
                with st.expander(f"Row {i+1}"):
                    st.json(doc)
                    
        except Exception as e:
            st.error(f"Error: {e}")

elif active_tab == "Backup":
    st.markdown("### Backup & Export")
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.markdown("#### Export")
        export_format = st.selectbox("Format", ["JSON", "CSV", "SQL"])
        
        if st.button("Export Data", type="primary"):
            st.info(f"Export functionality for {export_format} - coming soon!")
    
    with col2:
        st.markdown("#### Backup")
        if st.button("Create Backup", type="primary"):
            st.info("Backup functionality - coming soon!")
    
    st.markdown("---")
    st.caption(f"DB Manager • {conn['name']}")
