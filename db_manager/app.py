#!/usr/bin/env python3
"""
DB Manager - Universal Database Management
"""

import streamlit as st
from pymongo import MongoClient
import subprocess
import os
import json
from datetime import datetime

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
    section[data-testid="stSidebar"] { background: var(--bg-secondary) !important; border-right: 1px solid var(--border); width: 260px !important; }
    .top-bar { background: var(--bg-secondary); border-bottom: 1px solid var(--border); padding: 12px 20px; display: flex; gap: 12px; }
    .query-input { flex: 1; background: var(--bg-tertiary); border: 1px solid var(--border); border-radius: var(--radius); padding: 10px 16px; color: var(--text-primary); }
    .tab-nav { display: flex; gap: 4px; padding: 0 20px; background: var(--bg-secondary); border-bottom: 1px solid var(--border); }
    .tab-btn { background: transparent; border: none; color: var(--text-muted); padding: 12px 20px; cursor: pointer; font-weight: 500; border-bottom: 2px solid transparent; }
    .tab-btn:hover { color: var(--text-primary); }
    .tab-btn.active { color: var(--text-primary); border-bottom-color: var(--accent); }
    .tree-item { display: flex; align-items: center; padding: 6px 12px; cursor: pointer; color: var(--text-secondary); font-size: 13px; }
    .tree-item:hover { background: var(--bg-tertiary); color: var(--text-primary); }
    .tree-children { padding-left: 16px; }
    .db-badge { background: var(--bg-tertiary); padding: 2px 6px; border-radius: 3px; font-size: 10px; color: var(--text-muted); margin-left: auto; }
    .stButton > button { border-radius: 6px !important; font-weight: 500 !important; }
    .stTextInput > div > div > input { background: var(--bg-tertiary) !important; border: 1px solid var(--border) !important; color: var(--text-primary) !important; }
    h1, h2, h3 { color: var(--text-primary) !important; }
    .text-muted { color: var(--text-muted) !important; }
    .center-content { display: flex; flex-direction: column; align-items: center; justify-content: center; min-height: 70vh; text-align: center; }
    .welcome-title { font-size: 4rem; margin-bottom: 16px; }
    .welcome-subtitle { font-size: 1.5rem; margin-bottom: 8px; }
</style>
""", unsafe_allow_html=True)

# Session state
if 'connections' not in st.session_state: st.session_state.connections = []
if 'active_conn' not in st.session_state: st.session_state.active_conn = None
if 'active_tab' not in st.session_state: st.session_state.active_tab = "connect"
if 'expanded_items' not in st.session_state: st.session_state.expanded_items = set()

# Load connections
conn_file = f"{BASE_DIR}/Connections/connections.json"
if os.path.exists(conn_file):
    with open(conn_file, 'r') as f: st.session_state.connections = json.load(f)

# AUTO-LOAD SAVED CONNECTIONS
env_file = os.path.expanduser("~/.mongo_env")
if not st.session_state.connections and os.path.exists(env_file):
    with open(env_file, 'r') as f:
        for line in f:
            if line.startswith("MONGO_PASSWORD="):
                pwd = line.split("=", 1)[1].strip()
                if pwd:
                    # Auto-create connection from saved MongoDB
                    auto_conn = {
                        "id": "auto_mongo",
                        "name": "My MongoDB",
                        "type": "MongoDB",
                        "uri": "mongodb+srv://cluster.mongodb.net/database?replicaSet=cluster&tls=true&authSource=admin",
                        "retention": 30
                    }
                    st.session_state.connections = [auto_conn]
                    st.session_state.active_conn = auto_conn
                    with open(conn_file, 'w') as f: json.dump([auto_conn], f, indent=2)
                    break

def save_connections():
    with open(conn_file, 'w') as f: json.dump(st.session_state.connections, f, indent=2)

def test_mongo(uri):
    try:
        client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        client.admin.command('ping')
        return True, None
    except Exception as e: return False, str(e)

def get_dbs(uri):
    try:
        client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        return [d for d in client.list_database_names() if d not in ['admin', 'config', 'local']]
    except: return []

def get_colls(uri, db):
    try:
        client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        return client[db].list_collection_names()
    except: return []

# ==================== WELCOME SCREEN ====================
if not st.session_state.active_conn:
    st.markdown("""
    <div class="center-content">
        <div class="welcome-title">🗄️</div>
        <div class="welcome-subtitle">DB Manager</div>
        <p class="text-muted" style="margin-bottom: 32px;">Connect your database to get started</p>
    </div>
    """, unsafe_allow_html=True)
    
    col1, col2, col3 = st.columns([2, 1, 2])
    with col2:
        if st.button("Connect your DB", type="primary", use_container_width=True):
            st.session_state.show_add = True
        
        # Show saved connections
        if st.session_state.connections:
            st.markdown("---")
            st.markdown("### Recent Connections")
            for conn in st.session_state.connections:
                if st.button(f"🔗 {conn['name']} ({conn['type']})", key=f"conn_{conn['id']}", use_container_width=True):
                    st.session_state.active_conn = conn
                    st.rerun()
    
    st.stop()

# ==================== SIDEBAR ====================
conn = st.session_state.active_conn

with st.sidebar:
    st.markdown("### 🗄️ DB Manager")
    
    # Connections
    st.markdown("**connections**")
    for c in st.session_state.connections:
        is_active = c['id'] == conn['id']
        bg = "background: rgba(99, 102, 241, 0.15);" if is_active else ""
        if st.button(f"{'🔗' if c['id'] == conn['id'] else '○'} {c['name']}", key=f"sidebar_{c['id']}", use_container_width=True):
            st.session_state.active_conn = c
            st.rerun()
    
    # Add button
    if st.button("➕ Add", use_container_width=True):
        st.session_state.show_add = True
    
    # Per-connection settings
    if conn:
        st.markdown("---")
        st.markdown(f"**{conn['name']}**")
        new_ret = st.slider("Retention", 7, 90, conn.get('retention', 30))
        for c in st.session_state.connections:
            if c['id'] == conn['id']: c['retention'] = new_ret
        save_connections()

# ==================== TOP BAR ====================
st.markdown(f"""
<div class="top-bar">
    <input type="text" class="query-input" placeholder="Type a query or filter... (Ctrl+K)" />
    <span style="color: var(--text-muted);">{conn['name']}</span>
    <span style="background: var(--accent); padding: 4px 8px; border-radius: 4px; font-size: 11px;">{conn['type']}</span>
</div>
""", unsafe_allow_html=True)

# Tabs
tabs = ["Connect", "Visualize", "Table", "Backups"]
tab_cols = st.columns(len(tabs))
for i, tab in enumerate(tabs):
    with tab_cols[i]:
        active = st.session_state.active_tab == tab.lower()
        if st.button(tab, key=f"tab_{tab}", type="primary" if active else "secondary"):
            st.session_state.active_tab = tab.lower()
            st.rerun()

# ==================== TAB CONTENT ====================
if st.session_state.active_tab == "connect":
    st.markdown("### Connection")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown(f"**Name:** {conn['name']}")
        st.markdown(f"**Type:** {conn['type']}")
    with col2:
        if st.button("Test Connection"):
            if conn['type'] == 'MongoDB':
                ok, err = test_mongo(conn['uri'])
                if ok: st.success("✅ Connected!")
                else: st.error(f"❌ {err}")

elif st.session_state.active_tab == "visualize":
    st.markdown("### Schema Visualization")
    if conn['type'] == 'MongoDB':
        dbs = get_dbs(conn['uri'])
        selected = st.selectbox("Database", dbs)
        if selected:
            st.info("📊 Schema visualization - Use ChartDB.io for ER diagrams")

elif st.session_state.active_tab == "table":
    st.markdown("### Browse Data")
    if conn['type'] == 'MongoDB':
        dbs = get_dbs(conn['uri'])
        col1, col2 = st.columns(2)
        with col1: selected_db = st.selectbox("Database", dbs)
        with col2: 
            if selected_db:
                colls = get_colls(conn['uri'], selected_db)
                selected_coll = st.selectbox("Collection", colls)
        
        if selected_db and selected_coll:
            limit = st.slider("Documents", 1, 50, 10)
            try:
                client = MongoClient(conn['uri'], serverSelectionTimeoutMS=5000)
                docs = list(client[selected_db][selected_coll].find().limit(limit))
                for i, doc in enumerate(docs):
                    with st.expander(f"Document {i+1}"):
                        st.json(doc)
            except Exception as e: st.error(f"Error: {e}")

elif st.session_state.active_tab == "backups":
    st.markdown("### Backups")
    col1, col2 = st.columns(2)
    with col1:
        if st.button("💾 Backup Now", type="primary"):
            if conn['type'] == 'MongoDB':
                with st.spinner("Backing up..."):
                    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                    path = f"{BASE_DIR}/Backups/{conn['name']}_{ts}"
                    os.makedirs(path, exist_ok=True)
                    for db in get_dbs(conn['uri']):
                        subprocess.run(["mongodump", "--uri=" + conn['uri'], "--db=" + db, "--out=" + f"{path}/{db}", "--gzip"], capture_output=True)
                    st.success("Backup complete!")
    with col2:
        backups = [d for d in os.listdir(f"{BASE_DIR}/Backups") if conn['name'] in d]
        if backups:
            st.selectbox("Restore", backups)
            st.warning("⚠️ Will overwrite data")

st.markdown("---")
st.caption(f"DB Manager • {conn['name']} • Retention: {conn.get('retention', 30)}d")
