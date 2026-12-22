'use client';
import React, { useState, useEffect, useCallback } from 'react';
import axios from 'axios';
import ChatInterface from '../components/ChatInterface';
import VisualizationPanel from '../components/VisualizationPanel';
import MapView from '../components/MapView';
import SourceCitations from '../components/SourceCitations';
import StatsCards from '../components/StatsCards';
import ToastContainer, { useToast } from '../components/ToastNotification';
import ProfileExplorer from '../components/ProfileExplorer';
import AuthModal from '../components/AuthModal';
import AccountSpaceModal from '../components/AccountSpaceModal';
import { Layers, BookmarkPlus, Bookmark, Shield, Sparkles, User, Database, RefreshCw, Key } from 'lucide-react';
import { cyberAudio } from '../utils/cyberAudio';

export default function Dashboard({ faction = 'autobot', setFaction }) {
  const [loading, setLoading] = useState(false);
  const [queryResponse, setQueryResponse] = useState(null);
  const [anomalies, setAnomalies] = useState([]);
  const [showAnomalyBanner, setShowAnomalyBanner] = useState(false);
  const [showShortcuts, setShowShortcuts] = useState(false);
  const [showProfileExplorer, setShowProfileExplorer] = useState(false);
  const [showAccountSpace, setShowAccountSpace] = useState(false);
  const [showAuth, setShowAuth] = useState(false);
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(null);
  const [querySaved, setQuerySaved] = useState(false);
  const toast = useToast();

  const isAutobot = faction === 'autobot';

  // Load auth on mount
  useEffect(() => {
    const u = localStorage.getItem('oceaniq_user');
    const t = localStorage.getItem('oceaniq_token');
    if (u && t) { 
      try { setUser(JSON.parse(u)); } catch {}
      setToken(t); 
    }
  }, []);

  // Keyboard shortcuts
  useEffect(() => {
    const handler = (e) => {
      if (e.key === '?' && !e.ctrlKey && e.target.tagName !== 'INPUT') setShowShortcuts(s => !s);
      if (e.key === 'Escape') { setShowShortcuts(false); }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, []);

  const handleExecuteQuery = useCallback(async (queryText, queryOptions = {}) => {
    setLoading(true);
    setQueryResponse(null);
    setQuerySaved(false);
    cyberAudio.playEnergonCharge();

    try {
      const res = await axios.post('http://localhost:8000/api/v1/query', {
        query: queryText,
        filters: queryOptions,
      });
      setQueryResponse(res.data);
      cyberAudio.playQueryLock();

      if (res.data.anomalies?.length > 0) {
        setAnomalies(res.data.anomalies);
        setShowAnomalyBanner(true);
        cyberAudio.playAlert();
        toast.warning(`⚠️ ${res.data.anomalies.length} anomal${res.data.anomalies.length > 1 ? 'ies' : 'y'} detected!`);
      } else {
        setAnomalies([]);
        setShowAnomalyBanner(false);
      }
      toast.success('Cybertron Query completed');
    } catch {
      toast.error('Backend unreachable — no query data was loaded');
      cyberAudio.playQueryLock();
      setQueryResponse(null);
    } finally {
      setLoading(false);
    }
  }, [toast]);

  // Listen to preset command clicks from CyberHUDBar
  useEffect(() => {
    const handler = (e) => {
      if (e.detail?.query) handleExecuteQuery(e.detail.query);
    };
    window.addEventListener('oceaniq_run_preset', handler);
    return () => window.removeEventListener('oceaniq_run_preset', handler);
  }, [handleExecuteQuery]);

  const handleSaveQuery = async () => {
    cyberAudio.playClick();
    if (!user) { setShowAuth(true); return; }
    if (!queryResponse) return;

    // Local save fallback
    const existing = JSON.parse(localStorage.getItem('oceaniq_saved_queries') || '[]');
    const newEntry = {
      id: Date.now(),
      query_text: queryResponse.query,
      intent: queryResponse.intent,
      parameter: queryResponse.citations?.parameter || 'Temperature',
      region: queryResponse.citations?.region || 'Arabian Sea',
      answer_snippet: queryResponse.answer?.slice(0, 100) + '...',
      created_at: new Date().toISOString()
    };
    localStorage.setItem('oceaniq_saved_queries', JSON.stringify([newEntry, ...existing]));

    try {
      if (token) {
        await fetch('http://localhost:8000/api/v1/users/me/queries', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
          body: JSON.stringify({
            query_text: queryResponse.query,
            intent: queryResponse.intent,
            parameter: queryResponse.citations?.parameter,
            region: queryResponse.citations?.region,
            answer_snippet: queryResponse.answer,
          }),
        });
      }
    } catch {}
    
    setQuerySaved(true);
    toast.success('Query saved to Cybertron Vault!');
  };

  const handleAuthSuccess = (u, t) => { 
    setUser(u); 
    setToken(t); 
    toast.success(`Welcome to Cybertron, ${u.name}! 🤖`); 
  };

  return (
    <div className="space-y-5">
      {/* Cybertron Command Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center space-x-2">
          <button 
            onClick={() => { cyberAudio.playClick(); setShowProfileExplorer(true); }}
            className={`flex items-center space-x-2 text-xs font-orbitron font-bold px-4 py-2.5 rounded-xl border shadow-lg transition-all ${
              isAutobot 
                ? 'bg-gradient-to-r from-cyan-600 to-blue-700 hover:from-cyan-500 hover:to-blue-600 border-cyan-400 text-white shadow-cyan-500/20' 
                : 'bg-gradient-to-r from-fuchsia-600 to-purple-800 hover:from-fuchsia-500 hover:to-purple-700 border-fuchsia-400 text-white shadow-fuchsia-500/20'
            }`}
          >
            <Layers className="w-4 h-4" />
            <span>Profile Explorer</span>
          </button>

          <button 
            onClick={() => { cyberAudio.playClick(); setShowAccountSpace(true); }}
            className="flex items-center space-x-2 text-xs font-orbitron font-bold px-4 py-2.5 rounded-xl border bg-white/5 hover:bg-white/10 border-white/10 hover:border-cyan-400/40 text-slate-200 transition-all"
          >
            <Shield className="w-4 h-4 text-cyan-400" />
            <span>Account Space Workspace</span>
          </button>
        </div>

        {queryResponse && (
          <button 
            onClick={handleSaveQuery} 
            disabled={querySaved}
            className={`flex items-center space-x-2 text-xs font-orbitron font-bold px-4 py-2.5 rounded-xl border transition-all ${
              querySaved 
                ? 'bg-amber-500/10 border-amber-500/30 text-amber-300' 
                : 'bg-white/5 border-white/10 hover:border-cyan-400/40 text-slate-300 hover:text-white'
            }`}
          >
            {querySaved ? <Bookmark className="w-4 h-4 fill-current text-amber-400" /> : <BookmarkPlus className="w-4 h-4" />}
            <span>{querySaved ? 'Saved to Vault!' : 'Save to Vault'}</span>
          </button>
        )}
      </div>

      {/* Cybertron Stats Cards */}
      <StatsCards />

      {/* Anomaly Alert Banner */}
      {showAnomalyBanner && anomalies.length > 0 && (
        <div className="glass-card border-amber-500/40 bg-amber-950/30 p-3.5 flex items-center justify-between">
          <div className="flex items-center space-x-2">
            <span className="text-amber-400 text-xs font-orbitron font-bold">
              ⚠️ {anomalies.length} CYBERTRON ANOMAL{anomalies.length > 1 ? 'IES' : 'Y'} DETECTED — Z-SCORE &gt; 2.5
            </span>
          </div>
          <button 
            onClick={() => setShowAnomalyBanner(false)}
            className="text-xs font-orbitron font-bold text-amber-300 border border-amber-500/40 px-3 py-1 rounded-xl hover:bg-amber-500/20"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Main Command Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-5 flex flex-col space-y-5">
          <ChatInterface
            onExecuteQuery={handleExecuteQuery}
            loading={loading}
            currentAnswer={queryResponse?.answer}
            currentQuery={queryResponse?.query}
            faction={faction}
          />
          <SourceCitations citations={queryResponse?.citations} confidence={queryResponse?.confidence} />
        </div>

        <div className="lg:col-span-7 flex flex-col space-y-5">
          <VisualizationPanel chartData={queryResponse?.chart_data} forecastData={queryResponse?.forecast_data} />
          <MapView mapPoints={queryResponse?.map_points} />
        </div>
      </div>

      {/* Drawers & Modals */}
      <ProfileExplorer isOpen={showProfileExplorer} onClose={() => setShowProfileExplorer(false)} />
      <AuthModal 
        isOpen={showAuth} 
        onClose={() => setShowAuth(false)} 
        onSuccess={handleAuthSuccess} 
        faction={faction}
      />
      <AccountSpaceModal
        isOpen={showAccountSpace}
        onClose={() => setShowAccountSpace(false)}
        user={user}
        token={token}
        faction={faction}
        setFaction={setFaction}
        onRunQuery={handleExecuteQuery}
      />

      <ToastContainer />

      {/* Keyboard Shortcuts Overlay */}
      {showShortcuts && (
        <div className="fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4" onClick={() => setShowShortcuts(false)}>
          <div className="glass-card p-6 max-w-sm w-full border-cyan-500/40" onClick={e => e.stopPropagation()}>
            <h3 className="text-sm font-orbitron font-bold text-white mb-4">⌨️ CYBER COMMAND SHORTCUTS</h3>
            <div className="space-y-2.5 text-xs font-rajdhani">
              {[
                ['Enter', 'Execute Cyber Query'], 
                ['Esc', 'Clear / Close Overlay'], 
                ['?', 'Toggle Command Shortcuts']
              ].map(([k, d]) => (
                <div key={k} className="flex items-center justify-between">
                  <span className="text-slate-300 font-semibold">{d}</span>
                  <kbd className="bg-white/10 border border-white/20 px-2 py-1 rounded-lg text-xs font-mono text-cyan-300 font-bold">{k}</kbd>
                </div>
              ))}
            </div>
            <button onClick={() => setShowShortcuts(false)} className="mt-5 w-full text-center text-xs font-orbitron font-bold text-slate-400 hover:text-white">
              CLOSE (ESC)
            </button>
          </div>
        </div>
      )}

      <p className="text-center text-[10px] font-orbitron text-slate-500">
        Press <kbd className="bg-white/5 px-1.5 py-0.5 rounded border border-white/10 font-mono text-cyan-400">?</kbd> for Cyber Command shortcuts
      </p>
    </div>
  );
}
