'use client';
import React, { useState } from 'react';
import dynamic from 'next/dynamic';
import { BarChart2, Layers, FlaskConical, TrendingUp, Microscope, Download, Maximize2 } from 'lucide-react';

const Plot = dynamic(() => import('react-plotly.js'), { ssr: false });

const TABS = [
  { id: 'timeseries', label: 'Time Series', icon: TrendingUp },
  { id: 'depth', label: 'Depth Profile', icon: Layers },
  { id: 'ts', label: 'T-S Diagram', icon: Microscope },
  { id: 'bgc', label: 'BGC Params', icon: FlaskConical },
  { id: 'forecast', label: 'Forecast', icon: BarChart2 },
];

const DARK_LAYOUT = {
  paper_bgcolor: 'transparent',
  plot_bgcolor: 'rgba(0,0,0,0)',
  font: { color: '#94a3b8', family: 'Inter, system-ui' },
  margin: { l: 55, r: 30, t: 30, b: 45 },
  xaxis: { gridcolor: 'rgba(255,255,255,0.05)', tickfont: { color: '#64748b' }, zerolinecolor: 'rgba(255,255,255,0.1)' },
  yaxis: { gridcolor: 'rgba(255,255,255,0.05)', tickfont: { color: '#64748b' }, zerolinecolor: 'rgba(255,255,255,0.1)' },
  legend: { font: { color: '#e2e8f0' }, orientation: 'h', y: 1.12 },
};

function EmptyState({ label }) {
  return (
    <div className="h-64 flex flex-col items-center justify-center text-slate-500 space-y-4 relative overflow-hidden rounded-xl border border-white/5 bg-black/20 p-4">
      <div className="absolute inset-0 opacity-[0.03] bg-[url('/images/argo-schematic.png')] bg-cover bg-center pointer-events-none" />
      <img src="/images/argo-schematic.png" alt="ARGO Float Schematic" className="w-[120px] h-[80px] object-cover rounded-lg border border-cyan-500/20 shadow-md shadow-cyan-500/5 animate-pulse" />
      <div className="text-center relative z-10 space-y-1">
        <p className="text-xs font-orbitron font-bold text-cyan-300 uppercase tracking-widest">NO {label.toUpperCase()} DATA LOADED</p>
        <p className="text-[11px] text-slate-400 font-rajdhani max-w-xs mx-auto">
          Submit a cyber query via command console to load ARGO profile measurements.
        </p>
      </div>
    </div>
  );
}

function TimeSeriesTab({ chartData }) {
  if (!chartData) return <EmptyState label="time series" />;
  const unit = chartData.unit || '°C';
  const param = chartData.parameter || 'Temperature';
  const dates = chartData.date_data || chartData.x || [];
  const values = chartData.parameter_values || chartData.y || [];
  if (!dates.length || dates.length !== values.length) {
    return <EmptyState label="time series" />;
  }

  const traces = [{
    x: dates, y: values,
    mode: 'lines+markers', type: 'scatter',
    name: `${param} (${unit})`,
    line: { color: '#00d4ff', width: 2.5 },
    marker: { size: 5, color: '#00d4ff' },
  }];

  return (
    <Plot data={traces}
      layout={{ ...DARK_LAYOUT, autosize: true,
        xaxis: { ...DARK_LAYOUT.xaxis, type: 'date', title: { text: 'Date', font: { color: '#64748b' } } },
        yaxis: { ...DARK_LAYOUT.yaxis, title: { text: `${param} (${unit})`, font: { color: '#64748b' } } }
      }}
      useResizeHandler style={{ width: '100%', height: '280px' }}
      config={{ responsive: true, displayModeBar: false }} />
  );
}

function DepthProfileTab({ chartData }) {
  if (!chartData) return <EmptyState label="depth profile" />;
  const x = chartData.depth_parameter_values || (
    chartData.type === 'depth_profile' ? chartData.x : []
  );
  const y = chartData.pressure_data || (
    chartData.type === 'depth_profile' ? chartData.y : []
  );
  if (!x.length || x.length !== y.length) return <EmptyState label="depth profile" />;

  const traces = [{
    x, y, mode: 'lines+markers', type: 'scatter',
    name: chartData.parameter || 'Temperature',
    line: { color: '#6366f1', width: 3 },
    marker: { size: 6, color: '#818cf8' },
  }];

  return (
    <Plot data={traces}
      layout={{ ...DARK_LAYOUT, autosize: true,
        xaxis: { ...DARK_LAYOUT.xaxis, title: { text: `${chartData.parameter || 'Parameter'} (${chartData.unit || ''})`, font: { color: '#64748b' } } },
        yaxis: { ...DARK_LAYOUT.yaxis, autorange: 'reversed', title: { text: 'Pressure / Depth (dbar)', font: { color: '#64748b' } } }
      }}
      useResizeHandler style={{ width: '100%', height: '280px' }}
      config={{ responsive: true, displayModeBar: false }} />
  );
}

function TSDiagramTab({ chartData }) {
  if (!chartData) return <EmptyState label="T-S diagram" />;
  const pairs = (chartData.salinity_data || []).map((salinity, index) => ({
    salinity,
    temperature: chartData.temperature_data?.[index],
    pressure: chartData.pressure_data?.[index],
  })).filter(({ salinity, temperature, pressure }) =>
    Number.isFinite(salinity) &&
    Number.isFinite(temperature) &&
    Number.isFinite(pressure)
  );
  if (!pairs.length) return <EmptyState label="T-S diagram" />;

  const traces = [{
    x: pairs.map(({ salinity }) => salinity),
    y: pairs.map(({ temperature }) => temperature),
    mode: 'markers', type: 'scatter', name: 'Water Masses',
    marker: {
      size: 7,
      color: pairs.map(({ pressure }) => pressure),
      colorscale: 'Viridis',
      showscale: true,
      colorbar: { title: 'Depth (dbar)', tickfont: { color: '#64748b' }, titlefont: { color: '#64748b' } },
    },
  }];

  return (
    <Plot data={traces}
      layout={{ ...DARK_LAYOUT, autosize: true,
        xaxis: { ...DARK_LAYOUT.xaxis, title: { text: 'Salinity (PSU)', font: { color: '#64748b' } } },
        yaxis: { ...DARK_LAYOUT.yaxis, title: { text: 'Temperature (°C)', font: { color: '#64748b' } } }
      }}
      useResizeHandler style={{ width: '100%', height: '280px' }}
      config={{ responsive: true, displayModeBar: false }} />
  );
}

function BGCTab({ chartData }) {
  if (!chartData) return <EmptyState label="BGC" />;

  const pressure = chartData.pressure_data || [];
  const pairedValues = (values = []) => values.map((value, index) => ({
    value,
    pressure: pressure[index],
  })).filter(({ value, pressure: depth }) =>
    Number.isFinite(value) && Number.isFinite(depth)
  );
  const oxygen = pairedValues(chartData.oxygen_data);
  const chlorophyll = pairedValues(chartData.chl_data);
  if (!oxygen.length && !chlorophyll.length) {
    return (
      <div className="h-64 flex flex-col items-center justify-center text-slate-500 space-y-3">
        <FlaskConical className="w-10 h-10 text-slate-600" />
        <p className="text-sm font-medium text-slate-400">No BGC measurements in this query</p>
      </div>
    );
  }

  const traces = [];
  if (oxygen.length) {
    traces.push({ x: oxygen.map(({ value }) => value), y: oxygen.map(({ pressure: depth }) => depth), mode: 'lines+markers', name: 'O₂ (µmol/kg)', line: { color: '#10b981', width: 2.5 }, yaxis: 'y' });
  }
  if (chlorophyll.length) {
    traces.push({ x: chlorophyll.map(({ value }) => value), y: chlorophyll.map(({ pressure: depth }) => depth), mode: 'lines+markers', name: 'Chl-a (mg/m³)', line: { color: '#06b6d4', width: 2.5, dash: 'dot' }, yaxis: 'y' });
  }

  return (
    <Plot data={traces}
      layout={{ ...DARK_LAYOUT, autosize: true,
        xaxis: { ...DARK_LAYOUT.xaxis, title: { text: 'BGC Parameter Value', font: { color: '#64748b' } } },
        yaxis: { ...DARK_LAYOUT.yaxis, autorange: 'reversed', title: { text: 'Depth (dbar)', font: { color: '#64748b' } } }
      }}
      useResizeHandler style={{ width: '100%', height: '280px' }}
      config={{ responsive: true, displayModeBar: false }} />
  );
}

function ForecastTab({ forecastData, chartData }) {
  if (!forecastData?.forecast_series) return <EmptyState label="forecast" />;

  const hist = (chartData?.parameter_values || []).slice(-20);
  const histX = hist.map((_, i) => `T-${hist.length - i}`);
  const futureX = Array.from({ length: forecastData.forecast_series.length }, (_, i) => `T+${i + 1}`);

  const traces = [
    { x: histX, y: hist, mode: 'lines', name: 'Historical', line: { color: '#00d4ff', width: 2 }, fill: 'tozeroy', fillcolor: 'rgba(0,212,255,0.05)' },
    { x: futureX, y: forecastData.forecast_series, mode: 'lines+markers', name: 'LSTM Forecast', line: { color: '#f59e0b', width: 2.5, dash: 'dot' }, marker: { size: 7, color: '#fbbf24' } },
  ];

  return (
    <Plot data={traces}
      layout={{ ...DARK_LAYOUT, autosize: true,
        xaxis: { ...DARK_LAYOUT.xaxis, type: 'category', title: { text: 'Time Steps', font: { color: '#64748b' } } },
        yaxis: { ...DARK_LAYOUT.yaxis, title: { text: `${forecastData.parameter || chartData?.parameter || 'Parameter'} (${forecastData.unit || chartData?.unit || ''})`, font: { color: '#64748b' } } }
      }}
      useResizeHandler style={{ width: '100%', height: '280px' }}
      config={{ responsive: true, displayModeBar: false }} />
  );
}

export default function VisualizationPanel({ chartData, forecastData }) {
  const [activeTab, setActiveTab] = useState('timeseries');

  const handleDownload = () => {
    const plotDiv = document.querySelector('.js-plotly-plot');
    if (plotDiv && window.Plotly) {
      window.Plotly.downloadImage(plotDiv, { format: 'png', filename: `oceaniq-${activeTab}`, width: 1200, height: 600 });
    }
  };

  return (
    <div className="glass-card overflow-hidden">
      {/* Tab Header */}
      <div className="flex items-center justify-between border-b border-white/5 px-2">
        <div className="flex overflow-x-auto">
          {TABS.map(tab => {
            const Icon = tab.icon;
            return (
              <button key={tab.id} onClick={() => setActiveTab(tab.id)}
                className={`flex items-center space-x-1.5 px-4 py-3 text-xs font-semibold border-b-2 transition-all whitespace-nowrap ${activeTab === tab.id ? 'border-cyan-400 text-cyan-300' : 'border-transparent text-slate-500 hover:text-slate-300'}`}>
                <Icon className="w-3.5 h-3.5" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>
        <button onClick={handleDownload} title="Download chart as PNG"
          className="mr-2 p-1.5 text-slate-500 hover:text-cyan-400 transition-colors rounded-lg hover:bg-white/5">
          <Download className="w-4 h-4" />
        </button>
      </div>

      {/* Chart Area */}
      <div className="p-4">
        {activeTab === 'timeseries' && <TimeSeriesTab chartData={chartData} />}
        {activeTab === 'depth' && <DepthProfileTab chartData={chartData} />}
        {activeTab === 'ts' && <TSDiagramTab chartData={chartData} />}
        {activeTab === 'bgc' && <BGCTab chartData={chartData} />}
        {activeTab === 'forecast' && <ForecastTab forecastData={forecastData} chartData={chartData} />}
      </div>
    </div>
  );
}
