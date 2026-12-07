import { FormEvent, useEffect, useState } from "react";

const API = import.meta.env.VITE_API_URL ?? "http://localhost:8000/api/v1";
type Repository = {
  id: string;
  name: string;
  clone_url: string;
  default_branch: string;
  indexed: boolean;
  index_status: string;
  index_error?: string | null;
  indexed_commit_sha?: string | null;
  indexed_file_count: number;
  indexed_chunk_count: number;
};
type Task = {
  id: string;
  description: string;
  status: string;
  plan: Record<string, unknown>;
  test_result?: { passed?: boolean; exit_code?: number | null; timed_out?: boolean };
  pull_request_url?: string | null;
};
type TaskDiff = {
  base_commit_sha?: string | null;
  plan: { objective?: string; steps?: string[] };
  diff: string;
  patch_files: { path: string; content: string; explanation: string }[];
  review: { approved?: boolean; summary?: string; findings?: { severity: string; path?: string | null; finding: string }[] };
  review_approved: boolean;
  revision_count: number;
  retrieved_paths: string[];
  errors: string[];
  test_result: { passed?: boolean; exit_code?: number | null; timed_out?: boolean; duration_seconds?: number; stdout?: string; stderr?: string };
  pull_request_url?: string | null;
  pull_request_branch?: string | null;
  pull_request_commit_sha?: string | null;
  publish_error?: string | null;
};
type IndexStatusResponse = {
  status: string;
  error?: string | null;
  index_error?: string | null;
  indexed_commit_sha?: string | null;
  indexed_file_count?: number;
  indexed_chunk_count?: number;
};
type SearchResult = {
  path: string;
  symbol: string;
  content: string;
  start_line: number;
  end_line: number;
  score: number;
  retrieval_methods: string[];
};

export default function App() {
  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [taskDetails, setTaskDetails] = useState<Record<string, TaskDiff>>({});
  const [name, setName] = useState("My sample repository");
  const [cloneUrl, setCloneUrl] = useState("");
  const [description, setDescription] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<SearchResult[]>([]);
  const [selectedRepository, setSelectedRepository] = useState("");
  const [notice, setNotice] = useState("Connect a repository to start.");
  const [loading, setLoading] = useState(false);
  const [sandboxEnabled, setSandboxEnabled] = useState(false);

  async function request<T>(path: string, init?: RequestInit): Promise<T> {
    const response = await fetch(`${API}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail ?? response.statusText);
    }
    return response.json() as Promise<T>;
  }

  useEffect(() => {
    setNotice("API ready. Register a GitHub repository to begin.");
    request<{ sandbox_enabled: boolean }>("/health")
      .then((health) => setSandboxEnabled(Boolean(health.sandbox_enabled)))
      .catch(() => setSandboxEnabled(false));
  }, []);

  const selected = repositories.find((repo) => repo.id === selectedRepository);

  async function addRepository(event: FormEvent) {
    event.preventDefault();
    setLoading(true);
    try {
      const repo = await request<Repository>("/repositories", {
        method: "POST",
        body: JSON.stringify({ name, clone_url: cloneUrl, default_branch: "main" }),
      });
      setRepositories((current) => [...current, repo]);
      setSelectedRepository(repo.id);
      setNotice("Repository registered. Start indexing to enable semantic code search.");
      setCloneUrl("");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
    } finally {
      setLoading(false);
    }
  }

  async function indexRepository() {
    if (!selected) return;
    setLoading(true);
    try {
      await request(`/repositories/${selected.id}/index`, { method: "POST" });
      setRepositories((current) => current.map((repo) =>
        repo.id === selected.id ? { ...repo, index_status: "queued" } : repo
      ));
      setNotice("Indexing started. Refresh status to check progress.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
    } finally {
      setLoading(false);
    }
  }

  async function refreshIndexStatus() {
    if (!selected) return;
    setLoading(true);
    try {
      const status = await request<IndexStatusResponse>(`/repositories/${selected.id}/index`);
      setRepositories((current) => current.map((repo) =>
        repo.id === selected.id ? {
          ...repo,
          index_status: status.status,
          index_error: status.error ?? status.index_error ?? null,
          indexed_commit_sha: status.indexed_commit_sha ?? repo.indexed_commit_sha,
          indexed_file_count: status.indexed_file_count ?? repo.indexed_file_count,
          indexed_chunk_count: status.indexed_chunk_count ?? repo.indexed_chunk_count,
        } : repo
      ));
      setNotice(`Repository index status: ${status.status ?? "unknown"}`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
    } finally {
      setLoading(false);
    }
  }

  async function searchCode(event: FormEvent) {
    event.preventDefault();
    if (!selected) return;
    setLoading(true);
    setSearchResults([]);
    try {
      const response = await request<{ results: SearchResult[] }>(
        `/repositories/${selected.id}/search`,
        { method: "POST", body: JSON.stringify({ query: searchQuery, limit: 8 }) },
      );
      setSearchResults(response.results);
      setNotice(`Found ${response.results.length} relevant code chunks.`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
    } finally {
      setLoading(false);
    }
  }

  async function createTask(event: FormEvent) {
    event.preventDefault();
    if (!selectedRepository) {
      setNotice("Register a repository first.");
      return;
    }
    setLoading(true);
    try {
      const task = await request<Task>("/tasks", {
        method: "POST",
        body: JSON.stringify({
          repository_id: selectedRepository,
          description,
          base_branch: selected?.default_branch ?? "main",
          auto_test: true,
          create_pr: false,
        }),
      });
      setTasks((current) => [task, ...current]);
      setDescription("");
      setNotice(`Task ${task.id} queued. Run the agent to generate a reviewable patch.`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
    } finally {
      setLoading(false);
    }
  }

  async function runAgent(taskId: string) {
    setLoading(true);
    try {
      const response = await request<{ status: string; errors?: string[] }>(`/tasks/${taskId}/run`, {
        method: "POST",
      });
      const task = await request<Task>(`/tasks/${taskId}`);
      setTasks((current) => current.map((item) => item.id === taskId ? task : item));
      await loadTaskDiff(taskId);
      setNotice(response.status === "waiting_approval"
        ? "Patch generated, validated and approved by the AI reviewer. Human approval is now required."
        : `Agent finished with status: ${response.status}`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
    } finally {
      setLoading(false);
    }
  }

  async function loadTaskDiff(taskId: string) {
    try {
      const detail = await request<TaskDiff>(`/tasks/${taskId}/diff`);
      setTaskDetails((current) => ({ ...current, [taskId]: detail }));
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
    }
  }

  async function approvePatch(taskId: string) {
    setLoading(true);
    try {
      await request(`/tasks/${taskId}/approve`, {
        method: "POST",
        body: JSON.stringify({ comment: "Human review approved" }),
      });
      const task = await request<Task>(`/tasks/${taskId}`);
      setTasks((current) => current.map((item) => item.id === taskId ? task : item));
      await loadTaskDiff(taskId);
      setNotice("Patch approved. Run the isolated test step before creating a draft PR.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
    } finally {
      setLoading(false);
    }
  }

  async function executeApprovedPatch(taskId: string) {
    setLoading(true);
    try {
      const result = await request<{ status: string; test_result?: TaskDiff["test_result"] }>(
        `/tasks/${taskId}/execute`,
        { method: "POST" },
      );
      const task = await request<Task>(`/tasks/${taskId}`);
      setTasks((current) => current.map((item) => item.id === taskId ? task : item));
      await loadTaskDiff(taskId);
      setNotice(result.status === "completed"
        ? "Sandbox tests passed. You can now create a draft Pull Request."
        : `Sandbox execution finished: ${result.status}`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
    } finally {
      setLoading(false);
    }
  }

  async function publishDraftPR(taskId: string) {
    setLoading(true);
    try {
      const result = await request<{ pull_request_url: string; pull_request_number: number }>(
        `/tasks/${taskId}/publish`,
        { method: "POST" },
      );
      const task = await request<Task>(`/tasks/${taskId}`);
      setTasks((current) => current.map((item) => item.id === taskId ? task : item));
      await loadTaskDiff(taskId);
      setNotice(`Draft Pull Request #${result.pull_request_number} created.`);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
    } finally {
      setLoading(false);
    }
  }

  async function rejectPatch(taskId: string) {
    setLoading(true);
    try {
      await request(`/tasks/${taskId}/reject`, {
        method: "POST",
        body: JSON.stringify({ comment: "Human reviewer rejected this patch" }),
      });
      const task = await request<Task>(`/tasks/${taskId}`);
      setTasks((current) => current.map((item) => item.id === taskId ? task : item));
      setNotice("Patch rejected. No files were written.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : String(error));
    } finally {
      setLoading(false);
    }
  }

  return <main className="shell">
    <header className="topbar">
      <div className="brand"><span className="brand-mark">D</span><div><strong>DevPilot AI</strong><small>Autonomous Software Engineering</small></div></div>
      <span className="status"><i /> DEVELOPMENT</span>
    </header>
    <section className="hero">
      <p className="eyebrow">YOUR AI ENGINEERING WORKSPACE</p>
      <h1>Understand the code.<br/><span>Then change it with confidence.</span></h1>
      <p className="intro">Connect a GitHub repository, index Python source, and retrieve relevant code with combined semantic and keyword search.</p>
    </section>
    <section className="grid">
      <article className="panel">
        <div className="panel-heading"><div><p className="eyebrow">01 / SOURCE</p><h2>Connect repository</h2></div><span className="step">01</span></div>
        <form onSubmit={addRepository}>
          <label>Repository name<input value={name} onChange={(e) => setName(e.target.value)} required /></label>
          <label>GitHub HTTPS URL<input type="url" value={cloneUrl} onChange={(e) => setCloneUrl(e.target.value)} placeholder="https://github.com/org/project" required /></label>
          <button disabled={loading}>Register repository <span>↗</span></button>
        </form>
        <div className="repo-list">
          {repositories.map((repo) => <button className={selectedRepository === repo.id ? "repo selected" : "repo"} key={repo.id} onClick={() => { setSelectedRepository(repo.id); setSearchResults([]); }}>
            <span className="repo-icon">⌘</span><span><b>{repo.name}</b><small>{repo.clone_url}</small></span><em>{repo.index_status}</em>
          </button>)}
          {!repositories.length && <p className="empty">Your connected repositories will appear here.</p>}
        </div>
      </article>
      <article className="panel">
        <div className="panel-heading"><div><p className="eyebrow">02 / INDEX</p><h2>Repository intelligence</h2></div><span className="step">02</span></div>
        {selected ? <>
          <div className="index-summary">
            <div><small>INDEX STATUS</small><strong>{selected.index_status}</strong></div>
            <div><small>PYTHON FILES</small><strong>{selected.indexed_file_count}</strong></div>
            <div><small>CODE CHUNKS</small><strong>{selected.indexed_chunk_count}</strong></div>
          </div>
          <div className="index-actions">
            <button onClick={indexRepository} disabled={loading || selected.index_status === "indexing" || selected.index_status === "queued"}>Start indexing ↗</button>
            <button className="secondary" onClick={refreshIndexStatus} disabled={loading}>Refresh status</button>
          </div>
          {selected.index_error && <p className="error">{selected.index_error}</p>}
          {selected.indexed_commit_sha && <p className="commit">Indexed commit: {selected.indexed_commit_sha.slice(0, 12)}</p>}
          <form onSubmit={searchCode} className="search-form">
            <label>Search your codebase<input value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} placeholder="JWT expiry validation middleware" minLength={2} required /></label>
            <button disabled={loading || selected.index_status !== "indexed"}>Search code <span>⌕</span></button>
          </form>
          <div className="search-results">
            {searchResults.map((result, index) => <article className="result" key={`${result.path}-${result.start_line}-${index}`}>
              <div className="result-heading"><b>{result.symbol || "module"}</b><small>{result.path}:{result.start_line}-{result.end_line}</small></div>
              <pre>{result.content}</pre>
              <small>Matched by {result.retrieval_methods.join(" + ")} · score {result.score.toFixed(4)}</small>
            </article>)}
            {!searchResults.length && <p className="empty">Search results will appear here after indexing.</p>}
          </div>
        </> : <p className="empty">Select a registered repository to start indexing and search.</p>}
      </article>
    </section>
    <section className="panel activity">
      <div className="panel-heading"><div><p className="eyebrow">03 / ASSIGN</p><h2>Engineering task</h2></div><span className="step">03</span></div>
      <form onSubmit={createTask}>
        <label>What should DevPilot solve?<textarea value={description} onChange={(e) => setDescription(e.target.value)} minLength={8} rows={4} placeholder="Example: Find where expired JWTs are accepted and explain the validation flow." required /></label>
        <div className="guardrail"><span>◈</span><p><b>Human approval before execution</b><small>Approved patches are tested in a disposable container with network access disabled. Draft PR publishing is a separate action and requires passing tests.</small></p></div>
        <button disabled={loading || !description.trim() || !selectedRepository}>Create engineering task <span>↗</span></button>
      </form>
    </section>
    <section className="panel activity">
      <div className="panel-heading"><div><p className="eyebrow">04 / ACTIVITY</p><h2>Engineering tasks</h2></div><span className="count">{tasks.length} tasks</span></div>
      {tasks.length ? tasks.map((task) => <article className="task-card" key={task.id}>
        <div className="task-row"><div><b>{task.description}</b><small>{task.id}</small></div><span className="pill">{task.status}</span></div>
        <div className="task-actions">
          {task.status === "queued" && <button disabled={loading} onClick={() => runAgent(task.id)}>Run coding agent ↗</button>}
          {task.status === "waiting_approval" && <>
            <button className="secondary" disabled={loading} onClick={() => loadTaskDiff(task.id)}>Review patch</button>
            <button disabled={loading} onClick={() => approvePatch(task.id)}>Approve patch</button>
            <button className="danger" disabled={loading} onClick={() => rejectPatch(task.id)}>Reject</button>
          </>}
          {task.status === "failed" && <button className="secondary" disabled={loading} onClick={() => loadTaskDiff(task.id)}>View result</button>}
          {task.status === "approved" && <>
            <button className="secondary" disabled={loading} onClick={() => loadTaskDiff(task.id)}>View approved patch</button>
            <button disabled={loading || !sandboxEnabled} onClick={() => executeApprovedPatch(task.id)}>
              {sandboxEnabled ? "Apply approved patch & run tests" : "Sandbox not enabled"}
            </button>
          </>}
          {task.status === "testing" && <span className="pill">Sandbox tests running</span>}
          {task.status === "completed" && task.test_result?.passed && !task.pull_request_url &&
            <button disabled={loading} onClick={() => publishDraftPR(task.id)}>Create draft Pull Request ↗</button>}
          {task.pull_request_url && <a className="pr-link" href={task.pull_request_url} target="_blank" rel="noreferrer">Open Pull Request ↗</a>}
        </div>
        {taskDetails[task.id] && <div className="task-detail">
          <div className="detail-meta"><span>Base commit: {taskDetails[task.id].base_commit_sha?.slice(0, 12) ?? "n/a"}</span><span>Revisions: {taskDetails[task.id].revision_count}</span></div>
          {taskDetails[task.id].plan.objective && <p className="detail-summary"><b>Plan:</b> {taskDetails[task.id].plan.objective}</p>}
          {taskDetails[task.id].retrieved_paths.length > 0 && <p className="detail-paths"><b>Retrieved:</b> {taskDetails[task.id].retrieved_paths.join(", ")}</p>}
          {taskDetails[task.id].review.summary && <p className="detail-summary"><b>AI review:</b> {taskDetails[task.id].review.summary}</p>}
          {(taskDetails[task.id].review.findings ?? []).map((finding, index) => <p className="finding" key={index}><b>{finding.severity}</b> {finding.path ? `${finding.path}: ` : ""}{finding.finding}</p>)}
          {taskDetails[task.id].test_result?.passed !== undefined && <div className="test-result">
            <b>Sandbox tests: {taskDetails[task.id].test_result.passed ? "PASSED" : "FAILED"}</b>
            <small>Exit code: {taskDetails[task.id].test_result.exit_code ?? "n/a"} · Duration: {taskDetails[task.id].test_result.duration_seconds ?? "n/a"}s · Timed out: {String(Boolean(taskDetails[task.id].test_result.timed_out))}</small>
            {(taskDetails[task.id].test_result.stdout || taskDetails[task.id].test_result.stderr) &&
              <pre>{[taskDetails[task.id].test_result.stdout, taskDetails[task.id].test_result.stderr].filter(Boolean).join("\n")}</pre>}
          </div>}
          {taskDetails[task.id].publish_error && <p className="error">{taskDetails[task.id].publish_error}</p>}
          {taskDetails[task.id].pull_request_url && <p className="detail-paths">Draft PR: <a href={taskDetails[task.id].pull_request_url ?? undefined} target="_blank" rel="noreferrer">{taskDetails[task.id].pull_request_url}</a></p>}
          {taskDetails[task.id].errors.map((error, index) => <p className="error" key={index}>{error}</p>)}
          {taskDetails[task.id].diff && <pre className="diff-view">{taskDetails[task.id].diff}</pre>}
        </div>}
      </article>) : <p className="empty">No tasks yet. Register and index a repository before assigning coding tasks.</p>}
    </section>
    <footer><span>DEVPILOT AI</span><span>{notice}</span><span>HUMAN-IN-THE-LOOP BY DESIGN</span></footer>
  </main>;
}
