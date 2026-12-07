import { FormEvent, useEffect, useState } from "react";

const API = import.meta.env.VITE_API_URL ?? "http://localhost:8000/api/v1";
type Repository = { id: string; name: string; clone_url: string; indexed: boolean };
type Task = { id: string; description: string; status: string; plan: string[] };

export default function App() {
  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [name, setName] = useState("My sample repository");
  const [cloneUrl, setCloneUrl] = useState("");
  const [description, setDescription] = useState("");
  const [selectedRepository, setSelectedRepository] = useState("");
  const [notice, setNotice] = useState("Connect a repository to start.");
  const [loading, setLoading] = useState(false);

  async function request<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await fetch(`${API}${path}`, {
      ...init, headers: { "Content-Type": "application/json", ...init?.headers }
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail ?? response.statusText);
    }
    return response.json() as Promise<T>;
  }

  useEffect(() => { setNotice("API ready. Register a repository to begin."); }, []);

  async function addRepository(event: FormEvent) {
    event.preventDefault(); setLoading(true);
    try {
      const repo = await request<Repository>("/repositories", {
        method: "POST", body: JSON.stringify({ name, clone_url: cloneUrl, default_branch: "main" })
      });
      setRepositories((current) => [...current, repo]);
      setSelectedRepository(repo.id);
      setNotice("Repository registered. Remote indexing requires GitHub credentials and workspace policy.");
      setCloneUrl("");
    } catch (error) { setNotice(String(error)); }
    finally { setLoading(false); }
  }

  async function createTask(event: FormEvent) {
    event.preventDefault();
    if (!selectedRepository) { setNotice("Register a repository first."); return; }
    setLoading(true);
    try {
      const task = await request<Task>("/tasks", {
        method: "POST", body: JSON.stringify({
          repository_id: selectedRepository, description, base_branch: "main", auto_test: true, create_pr: false
        })
      });
      setTasks((current) => [task, ...current]);
      setDescription("");
      setNotice(`Task ${task.id} queued. Workflow execution is available through the task API.`);
    } catch (error) { setNotice(String(error)); }
    finally { setLoading(false); }
  }

  return <main className="shell">
    <header className="topbar">
      <div className="brand"><span className="brand-mark">D</span><div><strong>DevPilot AI</strong><small>Autonomous Software Engineering</small></div></div>
      <span className="status"><i /> DEVELOPMENT</span>
    </header>
    <section className="hero">
      <p className="eyebrow">YOUR AI ENGINEERING WORKSPACE</p>
      <h1>Ship better code.<br/><span>With an agent on your team.</span></h1>
      <p className="intro">Connect a repository, describe an engineering task, and review an AI-prepared change before it can be tested or published.</p>
    </section>
    <section className="grid">
      <article className="panel">
        <div className="panel-heading"><div><p className="eyebrow">01 / SOURCE</p><h2>Connect repository</h2></div><span className="step">01</span></div>
        <form onSubmit={addRepository}>
          <label>Repository name<input value={name} onChange={(e) => setName(e.target.value)} required /></label>
          <label>Clone URL<input type="url" value={cloneUrl} onChange={(e) => setCloneUrl(e.target.value)} placeholder="https://github.com/org/project" required /></label>
          <button disabled={loading}>Register repository <span>↗</span></button>
        </form>
        <div className="repo-list">
          {repositories.map((repo) => <button className={selectedRepository === repo.id ? "repo selected" : "repo"} key={repo.id} onClick={() => setSelectedRepository(repo.id)}>
            <span className="repo-icon">⌘</span><span><b>{repo.name}</b><small>{repo.clone_url}</small></span><em>{repo.indexed ? "Indexed" : "Registered"}</em>
          </button>)}
          {!repositories.length && <p className="empty">Your connected repositories will appear here.</p>}
        </div>
      </article>
      <article className="panel">
        <div className="panel-heading"><div><p className="eyebrow">02 / ASSIGN</p><h2>Create engineering task</h2></div><span className="step">02</span></div>
        <form onSubmit={createTask}>
          <label>What should DevPilot solve?<textarea value={description} onChange={(e) => setDescription(e.target.value)} minLength={8} rows={5} placeholder="Example: Investigate expired JWT acceptance in the authentication middleware. Add regression tests." required /></label>
          <div className="guardrail"><span>◈</span><p><b>Human approval required</b><small>Every proposed patch must be reviewed before execution or publishing.</small></p></div>
          <button disabled={loading || !description.trim()}>Create task <span>↗</span></button>
        </form>
      </article>
    </section>
    <section className="panel activity">
      <div className="panel-heading"><div><p className="eyebrow">03 / ACTIVITY</p><h2>Engineering tasks</h2></div><span className="count">{tasks.length} tasks</span></div>
      {tasks.length ? tasks.map((task) => <div className="task-row" key={task.id}><div><b>{task.description}</b><small>{task.id}</small></div><span className="pill">{task.status}</span></div>) : <p className="empty">No tasks yet. Register a repository and assign your first task.</p>}
    </section>
    <footer><span>DEVPILOT AI</span><span>{notice}</span><span>HUMAN-IN-THE-LOOP BY DESIGN</span></footer>
  </main>;
}
