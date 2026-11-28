import { useEffect, useState } from "react";

const API = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

export default function App() {
  const [sid, setSid] = useState("");
  const [sessions, setSessions] = useState([]);
  const [messages, setMessages] = useState([]);
  const [documents, setDocuments] = useState([]);
  const [selected, setSelected] = useState(null);
  const [draft, setDraft] = useState("");
  const [chatInput, setChatInput] = useState("");
  const [title, setTitle] = useState("Project Brief");
  const [format, setFormat] = useState("docx");
  const [findText, setFindText] = useState("");
  const [replaceText, setReplaceText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [health, setHealth] = useState({});

  useEffect(() => {
    async function start() {
      try {
        const h = await fetch(`${API}/api/health`).then((r) => r.json());
        setHealth(h);
        const listed = await fetch(`${API}/api/sessions`).then((r) => r.json());
        setSessions(listed.sessions || []);
        const saved = localStorage.getItem("document-studio-session");
        if (saved) {
          const r = await fetch(`${API}/api/sessions/${saved}`);
          if (r.ok) {
            const data = await r.json();
            setSid(saved); setMessages(data.messages || []); setDocuments(data.documents || []);
            return;
          }
        }
        const created = await fetch(`${API}/api/sessions`, { method: "POST" }).then((r) => r.json());
        localStorage.setItem("document-studio-session", created.id); setSid(created.id);
        const updated = await fetch(`${API}/api/sessions`).then((r) => r.json()); setSessions(updated.sessions || []);
      } catch { setError("API is unavailable. Start the FastAPI server and refresh."); }
    }
    start();
  }, []);

  async function refreshDocuments() {
    if (!sid) return;
    const data = await fetch(`${API}/api/sessions/${sid}/documents`).then((r) => r.json());
    setDocuments(data.documents || []);
  }

  async function newSession() {
    if (busy) return;
    setBusy(true); setError("");
    try {
      const r = await fetch(`${API}/api/sessions`, { method: "POST" });
      const created = await r.json(); if (!r.ok) throw new Error(created.detail || "Could not start a session");
      localStorage.setItem("document-studio-session", created.id);
      setSid(created.id); setMessages([]); setDocuments([]); setSelected(null); setDraft("");
      const listed = await fetch(`${API}/api/sessions`).then((r) => r.json()); setSessions(listed.sessions || []);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function switchSession(nextSid) {
    if (!nextSid || nextSid === sid || busy) return;
    setBusy(true); setError("");
    try {
      const r = await fetch(`${API}/api/sessions/${nextSid}`);
      const data = await r.json(); if (!r.ok) throw new Error(data.detail || "Could not open session");
      localStorage.setItem("document-studio-session", nextSid);
      setSid(nextSid); setMessages(data.messages || []); setDocuments(data.documents || []); setSelected(null); setDraft("");
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function send(e) {
    e.preventDefault();
    if (!chatInput.trim() || !sid || busy) return;
    const message = chatInput.trim(); setChatInput(""); setBusy(true); setError("");
    setMessages((items) => [...items, { role: "user", content: message }]);
    try {
      const r = await fetch(`${API}/api/sessions/${sid}/chat`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ message, document_id: selected?.id }) });
      const data = await r.json(); if (!r.ok) throw new Error(data.detail || "Chat failed");
      setMessages(data.messages || []);
      if (data.artifact) await refreshDocuments();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function upload(e) {
    const file = e.target.files?.[0]; if (!file || !sid) return;
    setBusy(true); setError(""); const form = new FormData(); form.append("file", file);
    try {
      const r = await fetch(`${API}/api/sessions/${sid}/documents`, { method: "POST", body: form });
      const data = await r.json(); if (!r.ok) throw new Error(data.detail || "Analysis failed");
      setSelected(data); setTitle(file.name.replace(/\.[^.]+$/, "")); setDraft(data.text || "");
      await refreshDocuments();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); e.target.value = ""; }
  }

  async function selectDocument(doc) {
    setError("");
    try {
      const r = await fetch(`${API}/api/sessions/${sid}/documents/${doc.id}`);
      const data = await r.json(); if (!r.ok) throw new Error(data.detail || "Could not load document");
      setSelected(data); setTitle(doc.filename.replace(/^edited-/, "").replace(/\.[^.]+$/, "")); setDraft(data.text || "");
    } catch (err) { setError(err.message); }
  }

  async function editDocument() {
    if (!selected?.id || !findText.trim()) { setError("Choose an uploaded file and enter the exact text to find."); return; }
    setBusy(true); setError("");
    try {
      const r = await fetch(`${API}/api/sessions/${sid}/documents/${selected.id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ replacements: [{ find: findText, replace: replaceText }] }) });
      const data = await r.json(); if (!r.ok) throw new Error(data.detail || "Edit failed");
      setSelected(data); setDraft(data.text || ""); await refreshDocuments();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function download(url, filename) {
    const r = await fetch(`${API}${url}`); if (!r.ok) throw new Error("Could not download the artifact");
    const blob = await r.blob(); const anchor = document.createElement("a"); anchor.href = URL.createObjectURL(blob); anchor.download = filename; anchor.click(); URL.revokeObjectURL(anchor.href);
  }

  async function generateFile() {
    if (!title.trim() || !draft.trim()) { setError("Add draft content before exporting."); return; }
    setBusy(true); setError("");
    try {
      const r = await fetch(`${API}/api/sessions/${sid}/generate`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title, content: draft, format }) });
      const data = await r.json(); if (!r.ok) throw new Error(data.detail || "Export failed");
      await download(data.download_url, data.filename); await refreshDocuments();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return <main className="shell">
    <header><div className="brand"><span className="mark">D</span><div><b>Document Studio</b><small>SESSION-BASED DOCUMENT WORKSPACE</small></div></div><div className="session-actions"><select className="session-select" value={sid} onChange={(e) => switchSession(e.target.value)} disabled={!sid || busy} aria-label="Choose session">{sessions.map((session) => <option key={session.id} value={session.id}>{session.id.slice(0, 8)} · {new Date(session.created_at).toLocaleString()}</option>)}{sessions.length === 0 && <option value={sid}>Session {sid.slice(0, 8) || "starting"}</option>}</select><button className="new-session" onClick={newSession} disabled={!sid || busy}>New session</button></div></header>
    <section className="intro"><p className="eyebrow">DOCUMENT GENERATION PLATFORM</p><h1>From source files to<br/><em>polished deliverables.</em></h1><p className="sub">Inspect a document, ask for source-grounded help, refine content, and export a Word document, presentation, or workbook.</p></section>
    {error && <div className="error">{error}</div>}
    <div className="workspace">
      <section className="panel source"><div className="panel-head"><div><small>01 / SOURCE</small><h2>Document library</h2></div><label className="upload">{busy ? "Working..." : "Upload file"}<input type="file" accept=".docx,.pptx,.xlsx" onChange={upload}/></label></div>
        <p className="muted">DOCX, PPTX, XLSX ? 15 MB maximum</p>
        {documents.length > 0 && <div className="doc-list">{documents.map((doc) => <button key={doc.id} className={`doc-item ${selected?.id === doc.id ? "active" : ""}`} onClick={() => selectDocument(doc)}><span>{doc.filename}</span><small>{doc.kind}{doc.is_artifact ? " ? output" : " ? source"}</small></button>)}</div>}
        {selected?.analysis && <div className="analysis"><div className="fileline"><strong>{selected.filename}</strong><span>{selected.kind}</span></div><details open><summary>Structure and formatting analysis</summary><pre>{JSON.stringify(selected.analysis, null, 2)}</pre></details><details><summary>Extracted text</summary><p>{selected.text || "No text found"}</p></details></div>}
        {!selected && <div className="empty">Upload a template to inspect text, headings, tables, layout, slide shapes, and spreadsheet cell styles.</div>}
        {selected && !selected.analysis && <div className="empty">Selected file. Upload it again to inspect structure.</div>}
        <div className="edit-box"><small>CONVERSATIONAL ARTIFACT EDIT</small><label className="field">Exact text to find<input value={findText} onChange={(e) => setFindText(e.target.value)} placeholder="Text in the uploaded file"/></label><label className="field">Replace with<input value={replaceText} onChange={(e) => setReplaceText(e.target.value)} placeholder="New text"/></label><button className="secondary" disabled={busy || !selected} onClick={editDocument}>Apply edit and save a copy</button><p className="hint">Text replacement keeps the Office document structure and formatting where the match is within a single text run or cell.</p></div>
        <label className="field">Draft content<textarea value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Write, paste, or edit content for the generated file..." rows="7"/></label>
      </section>
      <section className="panel chat"><div className="panel-head"><div><small>02 / AGENT WORKFLOW</small><h2>Conversation</h2></div><span className="live">{health.ai_enabled ? "AI ENABLED" : "LOCAL MODE"}</span></div>
        <div className="agent-flow"><span>Planner</span><i>?</i><span>Researcher</span><i>?</i><span>Writer</span><i>?</i><span>Verifier</span></div>
        <div className="messages">{messages.length === 0 ? <div className="empty">Ask about the uploaded documents, request a draft, or ask for web research.</div> : messages.map((m, i) => <article className={`message ${m.role}`} key={`${m.created_at || "m"}-${i}`}><small>{m.role}</small><p>{m.content}</p>{m.citations?.length > 0 && <div className="citations">{m.citations.map((c) => <a key={c.source_id} href={c.url || "#"} target={c.url ? "_blank" : undefined} rel="noreferrer" onClick={(e) => !c.url && e.preventDefault()} title={c.excerpt}>{c.source_id} ? {c.title}</a>)}</div>}{m.role === "assistant" && <button className="text-button" onClick={() => setDraft(m.content)}>Use response in draft</button>}</article>)}</div>
        <form onSubmit={send} className="composer"><input value={chatInput} onChange={(e) => setChatInput(e.target.value)} placeholder={'Ask, or say: Replace "old text" with "new text"...'} /><button disabled={!sid || busy}>{busy ? "..." : "Send"}</button></form><p className="hint">A selected source document is used for chat replacement edits. History persists in the database; web citations require TAVILY_API_KEY.</p>
      </section>
      <section className="panel export"><div className="panel-head"><div><small>03 / OUTPUT</small><h2>Generate a file</h2></div></div><div className="export-controls"><label className="field">Document title<input value={title} onChange={(e) => setTitle(e.target.value)}/></label><label className="field">Format<select value={format} onChange={(e) => setFormat(e.target.value)}><option value="docx">Word document (.docx)</option><option value="pptx">PowerPoint (.pptx)</option><option value="xlsx">Excel workbook (.xlsx)</option></select></label><button className="primary" onClick={generateFile} disabled={busy}>{busy ? "Preparing..." : "Generate and download"}</button></div><p className="hint">Generated files are saved to this session library. For a template edit, use the exact text replacement controls.</p><p className="hint">AI: {health.ai_enabled ? "configured" : "configure OPENAI_API_KEY"} ? Web: {health.web_research_enabled ? "configured" : "configure TAVILY_API_KEY"}</p></section>
    </div><footer>Local proof of concept <span>?</span> DOCX ? PPTX ? XLSX <span>?</span> PostgreSQL or SQLite</footer>
  </main>;
}
