import { useCallback, useEffect, useState } from "react";
import { Routes, Route, Navigate, NavLink, useNavigate, useLocation } from "react-router-dom";
import Sidebar from "./components/Sidebar.jsx";
import ElectronicChat from "./components/ElectronicChat.jsx";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Connections from "./pages/Connections.jsx";
import Scout from "./pages/Scout.jsx";
import Pipeline from "./pages/Pipeline.jsx";
import { reportProbe } from "./probe.js";
import Electronic from "./pages/Electronic.jsx";
import Tailor from "./pages/Tailor.jsx";
import Security from "./pages/Security.jsx";
import Users from "./pages/Users.jsx";
import Credits from "./pages/Credits.jsx";
import Privacy from "./pages/Privacy.jsx";
import Login from "./pages/Login.jsx";
import Signup from "./pages/Signup.jsx";
import { me as fetchMe, logout as apiLogout } from "./api.js";

const splash = {
  minHeight: "100dvh", display: "grid", placeItems: "center",
  color: "var(--muted)", fontSize: 14, fontWeight: 600,
};
const topbar = {
  display: "flex", justifyContent: "flex-end", alignItems: "center",
  gap: 10, marginBottom: 14, fontSize: 13, color: "var(--muted)",
};

export default function App() {
  // Ask the browser what it can do, once. Detection only — see probe.js for why it never blocks.
  useEffect(() => { reportProbe(); }, []);
  // undefined = still checking, null = anonymous, {email} = signed in
  const [user, setUser] = useState(undefined);
  const nav = useNavigate();
  const loc = useLocation();

  const check = useCallback(async () => {
    const u = await fetchMe();          // null on 401 / network error
    setUser(u && u.email ? u : null);
  }, []);

  // re-check on every navigation so a fresh session (after /login) is picked up
  useEffect(() => { check(); }, [check, loc.pathname]);
  // the phone drawer closes itself on every navigation
  const [menu, setMenu] = useState(false);
  useEffect(() => { setMenu(false); }, [loc.pathname]);

  async function doLogout() {
    try { await apiLogout(); } catch { /* clear locally regardless */ }
    setUser(null);
    nav("/login", { replace: true });
  }

  if (user === undefined) return <div style={splash}>Checking your session…</div>;

  const onAuthPage = loc.pathname === "/login" || loc.pathname === "/signup";

  // anonymous: only the auth screens are reachable
  if (!user) {
    return (
      <ErrorBoundary>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/signup" element={<Signup />} />
        {/* the licence attribution is public: the licences ask for it to be shown to everyone */}
        <Route path="/credits" element={<Credits />} />
        <Route path="/privacy" element={<Privacy />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
      </ErrorBoundary>
    );
  }

  // signed in: never sit on an auth screen
  if (onAuthPage) return <Navigate to="/" replace />;

  return (
    <div className="app">
      {/* PHONE: top app bar + drawer + bottom tabs (hidden on desktop by styles.css) */}
      <header className="mtop">
        <button className="mburger" type="button" aria-label="open the menu" onClick={() => setMenu(true)}>☰</button>
        <div className="brand"><span className="dot"></span>JobHunt<b>WOW</b></div>
        <button className="btn ghost sm" type="button" onClick={doLogout}>Sign out</button>
      </header>
      <Sidebar admin={!!user.admin} open={menu} onClose={() => setMenu(false)} />
      {menu && <div className="mscrim" onClick={() => setMenu(false)} />}
      <main className="main">
        <div className="dtop" style={topbar}>
          <span>{user.email}</span>
          <button className="btn ghost sm" type="button" onClick={doLogout}>Sign out</button>
        </div>
        {/* ONE PAGE'S RENDER ERROR MUST NOT TAKE THE CABINET WITH IT. The sidebar, the sign-out
            and the navigation stay usable; the page that threw shows the reason instead of a
            white screen. */}
        <ErrorBoundary>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/scout" element={<Scout />} />
          <Route path="/pipeline" element={<Pipeline />} />
          <Route path="/electronic" element={<Electronic />} />
          <Route path="/tailor" element={<Tailor />} />
          {/* the agent was renamed Hermes -> Electronic; keep old links working */}
          <Route path="/hermes" element={<Navigate to="/electronic" replace />} />
          <Route path="/connections" element={<Connections />} />
          {/* Administrator-only. The route is always mounted and the SERVER decides: hiding it
              from the menu is presentation, and anyone can type the URL. */}
          <Route path="/security" element={<Security />} />
          <Route path="/users" element={<Users />} />
          <Route path="/credits" element={<Credits />} />
          <Route path="/privacy" element={<Privacy />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </ErrorBoundary>
      </main>
      <ElectronicChat />
      <nav className="mtabs" aria-label="main">
        <NavLink to="/" end><span className="ico">🏠</span>Home</NavLink>
        <NavLink to="/scout"><span className="ico">🔎</span>Job Scout</NavLink>
        <NavLink to="/pipeline"><span className="ico">📋</span>Pipeline</NavLink>
        <NavLink to="/tailor"><span className="ico">📄</span>Tailor</NavLink>
        <button type="button" onClick={() => setMenu(true)}><span className="ico">☰</span>More</button>
      </nav>
    </div>
  );
}
