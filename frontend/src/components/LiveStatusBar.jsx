'use client';
import { useState, useEffect } from 'react';
import { RefreshCw, Activity, Database } from 'lucide-react';

function formatSyncDate(value) {
  if (!value) return 'Never';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Never';

  const today = new Date().toDateString() === date.toDateString();
  const formattedDate = date.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: today ? undefined : 'numeric',
  });
  const formattedTime = date.toLocaleTimeString(undefined, {
    hour: 'numeric',
    minute: '2-digit',
  });
  return `${today ? 'Today' : formattedDate}, ${formattedTime}`;
}

export default function LiveStatusBar() {
  const [status, setStatus] = useState({
    isLive: false,
    isSyncing: false,
    lastSyncAt: null,
    lastSyncError: null,
    activeFloats: null,
    totalProfiles: null,
  });
  const [syncing, setSyncing] = useState(false);
  const [syncMessage, setSyncMessage] = useState('');

  const fetchStatus = async () => {
    try {
      const res = await fetch('http://localhost:8000/api/v1/live/status');
      if (!res.ok) throw new Error(`Sync status request failed (${res.status})`);
      const data = await res.json();
      setStatus({
        isLive: Boolean(data.is_live),
        isSyncing: Boolean(data.is_syncing),
        lastSyncAt: data.last_sync_at ?? null,
        lastSyncError: data.last_sync_error ?? null,
        activeFloats: data.active_floats ?? null,
        totalProfiles: data.total_profiles ?? null,
      });
    } catch (e) {
      console.error('Unable to load sync status:', e);
    }
  };

  useEffect(() => {
    fetchStatus();
    const int = setInterval(fetchStatus, 30000);
    return () => clearInterval(int);
  }, []);

  const handleSync = async () => {
    setSyncing(true);
    setSyncMessage('');
    try {
      const res = await fetch('http://localhost:8000/api/v1/live/sync', { method: 'POST' });
      const result = await res.json();
      if (!res.ok) throw new Error(result.detail || `Sync failed (${res.status})`);
      setSyncMessage(result.message);
    } catch (e) {
      setSyncMessage(`Sync failed: ${e.message}`);
    } finally {
      await fetchStatus();
      window.dispatchEvent(new Event('oceaniq_sync_complete'));
      setSyncing(false);
    }
  };

  return (
    <div className="bg-[#020b18]/80 backdrop-blur-md border-b border-white/5 py-1.5 px-4 md:px-6 text-xs md:text-sm font-mono flex items-center justify-between">
      <div className="flex items-center space-x-4">
        <div className="flex items-center space-x-2">
          <div className={`w-2 h-2 rounded-full ${status.isLive ? 'bg-emerald-500 animate-pulse' : 'bg-amber-500'}`} />
          <span className={status.isLive ? 'text-emerald-400' : 'text-amber-400'}>
            {status.isLive ? 'Live Feed Active' : 'Stale Feed'}
          </span>
        </div>
        <div className="hidden md:flex items-center text-slate-400">
          <Activity className="w-3 h-3 mr-1" />
          <span>{status.activeFloats ?? '—'} floats | {status.totalProfiles ?? '—'} profiles</span>
        </div>
      </div>
      
      <div className="flex items-center space-x-4">
        <span className="text-slate-400 hidden sm:inline">
          Last sync: {status.isSyncing && !status.lastSyncAt ? 'Syncing...' : formatSyncDate(status.lastSyncAt)}
        </span>
        {(syncMessage || (status.lastSyncError && `Last sync failed: ${status.lastSyncError}`)) && (
          <span className="text-slate-400 hidden lg:inline" role="status">
            {syncMessage || `Last sync failed: ${status.lastSyncError}`}
          </span>
        )}
        <div className="flex items-center space-x-1 bg-ocean-900/50 px-2 py-0.5 rounded text-ocean-300 border border-ocean-800">
          <Database className="w-3 h-3" />
          <span className="text-[10px] uppercase">GDAC ERDDAP</span>
        </div>
        <button 
          onClick={handleSync}
          disabled={syncing || status.isSyncing}
          className="flex items-center space-x-1 text-slate-300 hover:text-white transition-colors"
        >
          <RefreshCw className={`w-3 h-3 ${syncing || status.isSyncing ? 'animate-spin' : ''}`} />
          <span>{syncing || status.isSyncing ? 'Syncing...' : 'Sync Now'}</span>
        </button>
      </div>
    </div>
  );
}
