import React, { useEffect, useState } from 'react';
import {
  Activity,
  Headphones,
  LogOut,
  MessageSquare,
  Package,
  PhoneCall,
  RefreshCw,
  ShieldCheck,
  Users,
} from 'lucide-react';
import { apiRequest, loginAdmin, logoutAdmin } from './api';

const TABS = [
  { id: 'overview', label: 'Analytics & Reports', icon: Activity },
  { id: 'calls', label: 'Calls & Transcripts', icon: PhoneCall },
  { id: 'refunds', label: 'Refund Approvals', icon: ShieldCheck },
  { id: 'customers', label: 'Customers & Orders', icon: Users },
  { id: 'simulator', label: 'Voice Test & Outbound', icon: MessageSquare },
];

function StatusBadge({ status }) {
  const s = (status || '').toLowerCase();
  let cls = 'badge-blue';
  if (['completed', 'approved', 'delivered', 'resolved'].includes(s)) cls = 'badge-green';
  else if (['pending_approval', 'in_transit', 'in_progress', 'transferred'].includes(s)) cls = 'badge-amber';
  else if (['rejected', 'failed', 'cancelled'].includes(s)) cls = 'badge-red';
  return <span className={`badge ${cls}`}>{status || 'unknown'}</span>;
}

export default function App() {
  const [authed, setAuthed] = useState(false);
  const [username, setUsername] = useState('admin');
  const [password, setPassword] = useState('');
  const [authError, setAuthError] = useState('');

  const [tab, setTab] = useState('overview');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const [analytics, setAnalytics] = useState(null);
  const [calls, setCalls] = useState([]);
  const [selectedCall, setSelectedCall] = useState(null);
  const [refunds, setRefunds] = useState([]);
  const [customers, setCustomers] = useState([]);
  const [orders, setOrders] = useState([]);

  // Simulator & Outbound Call state
  const [simPhone, setSimPhone] = useState('+919876543210');
  const [simCallSid, setSimCallSid] = useState('');
  const [simMessage, setSimMessage] = useState('');
  const [simHistory, setSimHistory] = useState([]);
  const [outboundCode, setOutboundCode] = useState('+91');
  const [outboundNumber, setOutboundNumber] = useState('');
  const [outboundStatus, setOutboundStatus] = useState('');
  const [outboundLoading, setOutboundLoading] = useState(false);

  function formatE164Phone(code, raw) {
    const stripped = raw.replace(/[\s\-()]/g, '');
    if (!stripped) return '';
    if (stripped.startsWith('+')) return stripped;
    const digits = code === '+91' ? stripped.replace(/^0+/, '') : stripped;
    return `${code}${digits}`;
  }

  function handleApiError(err, setter = setError) {
    setter(err.message);
    if (err.message.includes('Unauthorized')) {
      setAuthed(false);
    }
  }

  async function loadDashboardData() {
    setLoading(true);
    setError('');
    try {
      const [a, c, r, cu, o] = await Promise.all([
        apiRequest('/api/analytics'),
        apiRequest('/api/calls'),
        apiRequest('/api/refunds'),
        apiRequest('/api/customers'),
        apiRequest('/api/orders'),
      ]);
      setAnalytics(a);
      setCalls(c);
      setRefunds(r);
      setCustomers(cu);
      setOrders(o);
    } catch (err) {
      handleApiError(err);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (authed) {
      loadDashboardData();
    } else {
      apiRequest('/auth/me')
        .then(() => setAuthed(true))
        .catch(() => {});
    }
  }, [authed]);

  async function handleLogin(e) {
    e.preventDefault();
    setAuthError('');
    try {
      await loginAdmin(username, password);
      setAuthed(true);
      setPassword('');
    } catch (err) {
      setAuthError(err.message);
    }
  }

  async function openCallDetail(callSid) {
    try {
      const detail = await apiRequest(`/api/calls/${encodeURIComponent(callSid)}`);
      setSelectedCall(detail);
    } catch (err) {
      handleApiError(err);
    }
  }

  async function handleRefundDecision(refundId, decision) {
    try {
      await apiRequest(`/api/refunds/${refundId}/review`, {
        method: 'POST',
        body: JSON.stringify({ decision, note: `Reviewed from Admin Dashboard (${decision})` }),
      });
      await loadDashboardData();
    } catch (err) {
      handleApiError(err);
    }
  }

  async function handleSimSubmit(e) {
    e.preventDefault();
    if (!simMessage.trim()) return;
    setError('');
    try {
      const res = await apiRequest('/api/simulator/turn', {
        method: 'POST',
        body: JSON.stringify({
          call_sid: simCallSid,
          caller_phone: simPhone,
          message: simMessage,
        }),
      });
      setSimCallSid(res.call_sid);
      setSimHistory((prev) => [
        ...prev,
        { speaker: 'customer', text: simMessage },
        {
          speaker: 'ai',
          agent: res.agent,
          intent: res.intent,
          text: res.reply,
          handoff: res.handoff_required,
          approval: res.requires_human_approval,
        },
      ]);
      setSimMessage('');
      await loadDashboardData();
    } catch (err) {
      handleApiError(err);
    }
  }

  async function handleOutboundCall(e) {
    e.preventDefault();
    if (outboundLoading) return;
    const formattedPhone = formatE164Phone(outboundCode, outboundNumber);
    if (!/^\+[1-9]\d{6,14}$/.test(formattedPhone)) {
      setOutboundStatus('Error: Please enter a valid mobile number (e.g. 8815730076 with +91).');
      return;
    }
    setOutboundLoading(true);
    setOutboundStatus('');
    try {
      const res = await apiRequest('/voice/outgoing', {
        method: 'POST',
        body: JSON.stringify({ to_number: formattedPhone }),
      });
      setOutboundStatus(`Call initiated to ${formattedPhone}! SID: ${res.call_sid}`);
      await loadDashboardData();
    } catch (err) {
      handleApiError(err, (msg) => setOutboundStatus(`Error: ${msg}`));
    } finally {
      setOutboundLoading(false);
    }
  }

  if (!authed) {
    return (
      <div className="login-shell">
        <form className="login-card" onSubmit={handleLogin}>
          <div className="brand">
            <Headphones size={24} color="#3b82f6" />
            <span>ShopEase Voice AI Admin</span>
          </div>
          <p style={{ color: 'var(--muted)', fontSize: '0.9rem' }}>
            Sign in with your configured admin account to view call transcripts, analytics, and refund approvals.
          </p>
          {authError && <div className="error-banner">{authError}</div>}
          <label style={{ fontSize: '0.85rem' }}>Username</label>
          <input value={username} onChange={(e) => setUsername(e.target.value)} required />
          <label style={{ fontSize: '0.85rem' }}>Password</label>
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required />
          <button className="btn btn-primary" type="submit">
            Sign In
          </button>
        </form>
      </div>
    );
  }

  return (
    <div className="app-layout">
      <aside className="sidebar">
        <div className="brand">
          <Headphones size={22} color="#3b82f6" />
          <span>ShopEase Voice AI</span>
        </div>
        {TABS.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              className={`nav-btn ${tab === item.id ? 'active' : ''}`}
              onClick={() => setTab(item.id)}
            >
              <Icon size={17} />
              <span>{item.label}</span>
            </button>
          );
        })}
        <div className="nav-footer">
          <button
            className="nav-btn"
            onClick={async () => {
              await logoutAdmin();
              setAuthed(false);
            }}
          >
            <LogOut size={17} />
            <span>Sign Out</span>
          </button>
        </div>
      </aside>

      <main className="main-content">
        <div className="header-row">
          <div>
            <h2>{TABS.find((t) => t.id === tab)?.label}</h2>
            <p style={{ color: 'var(--muted)', fontSize: '0.88rem' }}>
              E-Commerce Autonomous Calling & Support Control Center
            </p>
          </div>
          <button className="btn" onClick={loadDashboardData} disabled={loading}>
            <RefreshCw size={14} style={{ marginRight: 6, verticalAlign: 'middle' }} />
            {loading ? 'Refreshing...' : 'Refresh'}
          </button>
        </div>

        {error && <div className="error-banner">{error}</div>}

        {tab === 'overview' && analytics && (
          <>
            <div className="kpi-grid">
              <div className="card">
                <div className="kpi-label">Total Calls</div>
                <div className="kpi-value">{analytics.total_calls}</div>
              </div>
              <div className="card">
                <div className="kpi-label">Incoming / Outgoing</div>
                <div className="kpi-value">
                  {analytics.inbound_calls} / {analytics.outbound_calls}
                </div>
              </div>
              <div className="card">
                <div className="kpi-label">Successful Calls</div>
                <div className="kpi-value">{analytics.successful_calls}</div>
              </div>
              <div className="card">
                <div className="kpi-label">Avg Call Duration</div>
                <div className="kpi-value">{analytics.average_duration_seconds}s</div>
              </div>
              <div className="card">
                <div className="kpi-label">AI Resolution Rate</div>
                <div className="kpi-value">{analytics.ai_resolution_rate}%</div>
              </div>
              <div className="card">
                <div className="kpi-label">Human Handoff Count</div>
                <div className="kpi-value">{analytics.human_handoff_count}</div>
              </div>
            </div>

            <div className="grid-2">
              <div className="card">
                <h3>Call Outcome Breakdown</h3>
                {(analytics.status_breakdown || []).length === 0 ? (
                  <p style={{ color: 'var(--muted)', marginTop: '0.75rem' }}>
                    No calls recorded yet. Make a test call or run the Voice Simulator!
                  </p>
                ) : (
                  analytics.status_breakdown.map((item) => {
                    const pct = analytics.total_calls
                      ? Math.round((item.value / analytics.total_calls) * 100)
                      : 0;
                    return (
                      <div className="bar-row" key={item.name}>
                        <div className="bar-meta">
                          <span>{item.name}</span>
                          <span>{item.value} ({pct}%)</span>
                        </div>
                        <div className="bar-track">
                          <div className="bar-fill" style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                    );
                  })
                )}
              </div>

              <div className="card">
                <h3>Language Distribution & Operations</h3>
                <div style={{ marginTop: '0.75rem', display: 'grid', gap: '0.5rem' }}>
                  <div>Pending Human Refund Approvals: <strong>{analytics.pending_refunds}</strong></div>
                  <div>Registered Customers: <strong>{analytics.total_customers}</strong></div>
                  <div>Active Store Orders: <strong>{analytics.total_orders}</strong></div>
                </div>
                {(analytics.language_breakdown || []).map((item) => {
                  const pct = analytics.total_calls
                    ? Math.round((item.value / analytics.total_calls) * 100)
                    : 0;
                  return (
                    <div className="bar-row" key={item.name}>
                      <div className="bar-meta">
                        <span>{item.name}</span>
                        <span>{item.value}</span>
                      </div>
                      <div className="bar-track">
                        <div className="bar-fill" style={{ width: `${pct}%`, background: 'var(--green)' }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </>
        )}

        {tab === 'calls' && (
          <div className="grid-2">
            <div className="card">
              <h3>Call History & Summaries</h3>
              <table style={{ marginTop: '0.75rem' }}>
                <thead>
                  <tr>
                    <th>Call SID</th>
                    <th>Direction</th>
                    <th>Status</th>
                    <th>Duration</th>
                    <th>Summary</th>
                  </tr>
                </thead>
                <tbody>
                  {calls.map((c) => (
                    <tr
                      key={c.call_sid}
                      onClick={() => openCallDetail(c.call_sid)}
                      style={{ cursor: 'pointer' }}
                    >
                      <td><strong>{c.call_sid}</strong><br /><small>{c.from_number}</small></td>
                      <td>{c.direction}</td>
                      <td>
                        <StatusBadge status={c.status} />
                        {c.handoff_required && <div><small>Human Handoff</small></div>}
                      </td>
                      <td>{c.duration_seconds}s</td>
                      <td>{c.summary || 'No summary yet'}</td>
                    </tr>
                  ))}
                  {calls.length === 0 && (
                    <tr><td colSpan={5} style={{ color: 'var(--muted)' }}>No calls recorded yet.</td></tr>
                  )}
                </tbody>
              </table>
            </div>

            <div className="card">
              <h3>Conversation Transcript</h3>
              {!selectedCall ? (
                <p style={{ color: 'var(--muted)', marginTop: '0.75rem' }}>
                  Click any call row on the left to inspect its full Hindi/English transcript and agent routing.
                </p>
              ) : (
                <>
                  <div style={{ marginTop: '0.5rem', fontSize: '0.88rem', color: 'var(--muted)' }}>
                    <strong>{selectedCall.call_sid}</strong> • {selectedCall.language} •{' '}
                    <StatusBadge status={selectedCall.status} />
                  </div>
                  <div className="transcript-box">
                    {selectedCall.transcripts.map((t) => (
                      <div className={`bubble ${t.speaker}`} key={t.id}>
                        <div style={{ fontSize: '0.75rem', color: 'var(--muted)', marginBottom: 2 }}>
                          {t.speaker.toUpperCase()} ({t.agent_name})
                        </div>
                        <div>{t.text}</div>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </div>
          </div>
        )}

        {tab === 'refunds' && (
          <div className="card">
            <h3>Refund Requests & Human-in-the-Loop Approvals</h3>
            <table style={{ marginTop: '0.75rem' }}>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Order</th>
                  <th>Customer</th>
                  <th>Amount</th>
                  <th>Reason</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {refunds.map((r) => (
                  <tr key={r.id}>
                    <td>#{r.id}</td>
                    <td><strong>{r.order_number}</strong></td>
                    <td>{r.customer_name}<br /><small>{r.customer_phone}</small></td>
                    <td>Rs. {r.amount}</td>
                    <td>{r.reason}</td>
                    <td><StatusBadge status={r.status} /></td>
                    <td>
                      {r.status === 'pending_approval' ? (
                        <div style={{ display: 'flex', gap: '0.5rem' }}>
                          <button className="btn btn-green" onClick={() => handleRefundDecision(r.id, 'approved')}>
                            Approve
                          </button>
                          <button className="btn btn-red" onClick={() => handleRefundDecision(r.id, 'rejected')}>
                            Reject
                          </button>
                        </div>
                      ) : (
                        <small style={{ color: 'var(--muted)' }}>Reviewed by {r.reviewed_by || 'policy'}</small>
                      )}
                    </td>
                  </tr>
                ))}
                {refunds.length === 0 && (
                  <tr><td colSpan={7} style={{ color: 'var(--muted)' }}>No refund requests yet.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        )}

        {tab === 'customers' && (
          <div className="grid-2">
            <div className="card">
              <h3>Customers</h3>
              <table style={{ marginTop: '0.75rem' }}>
                <thead>
                  <tr><th>Name</th><th>Phone</th><th>Language</th><th>Orders</th></tr>
                </thead>
                <tbody>
                  {customers.map((c) => (
                    <tr key={c.id}>
                      <td><strong>{c.name}</strong><br /><small>{c.email}</small></td>
                      <td>{c.phone}</td>
                      <td>{c.preferred_language}</td>
                      <td>{c.order_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="card">
              <h3><Package size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />Orders</h3>
              <table style={{ marginTop: '0.75rem' }}>
                <thead>
                  <tr><th>Order</th><th>Items</th><th>Delivery</th><th>Status</th></tr>
                </thead>
                <tbody>
                  {orders.map((o) => (
                    <tr key={o.id}>
                      <td><strong>{o.order_number}</strong><br /><small>Rs. {o.total_amount}</small></td>
                      <td>{o.items_summary}<br /><small>{o.customer_name}</small></td>
                      <td>{o.delivery_date}<br /><small>{o.delivery_slot}</small></td>
                      <td><StatusBadge status={o.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {tab === 'simulator' && (
          <div className="grid-2">
            <div className="card">
              <h3>Multi-Agent Conversation Tester</h3>
              <p style={{ color: 'var(--muted)', fontSize: '0.85rem', marginTop: 4 }}>
                Test Supervisor, Order, Refund, Product, Support, and Human Handoff routing live with DB & Redis state.
              </p>
              <form onSubmit={handleSimSubmit} style={{ display: 'grid', gap: '0.75rem', marginTop: '1rem' }}>
                <input
                  value={simPhone}
                  onChange={(e) => setSimPhone(e.target.value)}
                  placeholder="Caller Phone (+919876543210)"
                />
                <div style={{ display: 'flex', gap: '0.5rem' }}>
                  <input
                    style={{ flex: 1 }}
                    value={simMessage}
                    onChange={(e) => setSimMessage(e.target.value)}
                    placeholder="e.g. Check order ORD-1001 or Request refund for ORD-1002"
                  />
                  <button className="btn btn-primary" type="submit">Send</button>
                </div>
              </form>
              <div className="transcript-box">
                {simHistory.map((m, idx) => (
                  <div className={`bubble ${m.speaker}`} key={idx}>
                    {m.agent && (
                      <div style={{ fontSize: '0.75rem', color: 'var(--muted)' }}>
                        Agent: {m.agent} | Intent: {m.intent}
                        {m.approval ? ' | HITL Approval Created' : ''}
                        {m.handoff ? ' | Handoff Triggered' : ''}
                      </div>
                    )}
                    <div>{m.text}</div>
                  </div>
                ))}
              </div>
            </div>

            <div className="card">
              <h3>Trigger Real Outbound Twilio Call</h3>
              <p style={{ color: 'var(--muted)', fontSize: '0.85rem', marginTop: 4 }}>
                Places a real call through Twilio using your configured tunnel URL and Twilio credentials.
              </p>
              <div style={{ marginTop: '0.75rem' }}>
                <button
                  type="button"
                  className="btn"
                  style={{ fontSize: '0.8rem', padding: '0.35rem 0.65rem' }}
                  onClick={() => {
                    setOutboundCode('+91');
                    setOutboundNumber('8815730076');
                  }}
                >
                  Use Verified Test Number (+91 8815730076)
                </button>
              </div>
              <form onSubmit={handleOutboundCall} style={{ display: 'grid', gap: '0.75rem', marginTop: '0.75rem' }}>
                <div style={{ display: 'flex', gap: '0.5rem' }}>
                  <select
                    aria-label="Country code"
                    value={outboundCode}
                    onChange={(e) => setOutboundCode(e.target.value)}
                    style={{ width: 110 }}
                  >
                    <option value="+91">+91 (IN)</option>
                    <option value="+1">+1 (US)</option>
                    <option value="+44">+44 (UK)</option>
                    <option value="">Custom (+)</option>
                  </select>
                  <input
                    type="tel"
                    inputMode="tel"
                    autoComplete="tel"
                    style={{ flex: 1 }}
                    value={outboundNumber}
                    onChange={(e) => setOutboundNumber(e.target.value)}
                    placeholder={outboundCode ? '8815730076' : '+918815730076'}
                  />
                </div>
                {outboundNumber.trim() && (
                  <small style={{ color: 'var(--muted)' }}>
                    Will dial: <strong>{formatE164Phone(outboundCode, outboundNumber)}</strong>
                  </small>
                )}
                <button className="btn btn-primary" type="submit" disabled={outboundLoading}>
                  {outboundLoading ? 'Calling...' : 'Start Outbound Call'}
                </button>
              </form>
              {outboundStatus && (
                <p style={{ marginTop: '0.85rem', fontSize: '0.9rem' }}>{outboundStatus}</p>
              )}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
