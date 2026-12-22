'use client';
import { useState, useEffect } from 'react';
import { Satellite, Database, Activity, Clock } from 'lucide-react';

function formatSyncDate(value, isSyncing) {
  if (!value) return isSyncing ? 'Syncing...' : 'Never';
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

export default function StatsCards() {
  const [stats, setStats] = useState({
    activeFloats: null,
    totalProfiles: null,
    measurements: null,
    lastSyncAt: null,
    isSyncing: false,
  });
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchStats = async () => {
      try {
        const res = await fetch('http://localhost:8000/api/v1/stats');
        if (!res.ok) throw new Error(`Stats request failed (${res.status})`);
        const data = await res.json();
        setStats({
          activeFloats: data.active_floats ?? null,
          totalProfiles: data.total_profiles ?? null,
          measurements: data.measurements ?? null,
          lastSyncAt: data.last_sync ?? null,
          isSyncing: Boolean(data.is_syncing),
        });
      } catch (e) {
        console.error('Unable to load dashboard stats:', e);
      } finally {
        setLoading(false);
      }
    };
    fetchStats();
    const interval = setInterval(fetchStats, 30000);
    window.addEventListener('oceaniq_sync_complete', fetchStats);
    return () => {
      clearInterval(interval);
      window.removeEventListener('oceaniq_sync_complete', fetchStats);
    };
  }, []);

  const formatCount = value => {
    if (value == null) return '—';
    return value > 1000 ? `${(value / 1000).toFixed(1)}K` : value;
  };

  const cards = [
    { label: 'Active Floats', value: formatCount(stats.activeFloats), icon: Satellite, color: 'text-teal-400', bg: 'bg-teal-400/10' },
    { label: 'Total Profiles', value: formatCount(stats.totalProfiles), icon: Database, color: 'text-blue-400', bg: 'bg-blue-400/10' },
    { label: 'Measurements', value: formatCount(stats.measurements), icon: Activity, color: 'text-indigo-400', bg: 'bg-indigo-400/10' },
    { label: 'Last Sync', value: formatSyncDate(stats.lastSyncAt, stats.isSyncing), icon: Clock, color: 'text-amber-400', bg: 'bg-amber-400/10' },
  ];

  if (loading) {
    return (
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {[1,2,3,4].map(i => (
          <div key={i} className="glass-card h-24 skeleton-loading rounded-xl"></div>
        ))}
      </div>
    );
  }

  return (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
      {cards.map((card, i) => {
        const Icon = card.icon;
        return (
          <div key={i} className="glass-card p-4 flex items-center space-x-4 group cursor-default">
            <div className={`p-3 rounded-lg ${card.bg} group-hover:scale-110 transition-transform`}>
              <Icon className={`w-6 h-6 ${card.color}`} />
            </div>
            <div>
              <div className="text-2xl font-bold tracking-tight text-white">{card.value}</div>
              <div className="text-sm text-slate-400">{card.label}</div>
            </div>
          </div>
        );
      })}
    </div>
  );
}
