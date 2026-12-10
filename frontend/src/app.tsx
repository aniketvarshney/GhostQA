import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import {
  Activity, ArrowDownToLine, ArrowLeft, ArrowRight, ArrowUpRight, Bug, ChartNoAxesCombined,
  CircleCheck, CircleDot, FlaskConical, Ghost, Globe2, History, Layers3, Monitor, Play,
  Plus, Search, Terminal, Timer, Workflow,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, artifact, date, duration, pretty, terminal } from './api'
import type { Coverage, Evaluation, Finding, Metrics, Run } from './api'
import { RunForm, LiveRun } from './run'

const links = [
  {hash: 'overview', label: 'Overview', icon: Layers3},
  {hash: 'sessions', label: 'Testing sessions', icon: History},
  {hash: 'findings', label: 'Bug reports', icon: Bug},
  {hash: 'coverage', label: 'Coverage & analytics', icon: ChartNoAxesCombined},
  {hash: 'evaluation', label: 'Evaluation', icon: FlaskConical},
]

function currentPage() {
  return window.location.hash.slice(1) || 'overview'
}

export function App() {
  const [page, setPage] = useState(currentPage)
  const [runs, setRuns] = useState<Run[]>([])
  const [metrics, setMetrics] = useState<Metrics>()
  const [error, setError] = useState('')
  const [loaded, setLoaded] = useState(false)
  const refresh = () => {
    Promise.all([api.runs(), api.metrics()])
      .then(([items, totals]) => { setRuns(items); setMetrics(totals); setError('') })
      .catch(e => setError(e.message))
      .finally(() => setLoaded(true))
  }

  useEffect(() => {
    refresh()
    const onHash = () => { setPage(currentPage()); refresh() }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const section = page.split('/')[0]
  const active = section === 'run' ? 'sessions' : section
  const heading = links.find(link => link.hash === active)?.label || 'New session'
  const healthy = loaded && !error
  const runId = section === 'run' ? page.split('/')[1] : undefined

  return <div className="shell">
    <aside className="sidebar">
      <a href="#overview" className="brand"><span className="brand-mark"><Ghost size={22}/></span>
        <span><strong>GhostQA</strong><small>Testing workspace</small></span></a>
      <nav aria-label="Workspace">
        <p className="nav-caption">Workspace</p>
        {links.map(({hash, label, icon: Icon}) => <a key={hash} href={`#${hash}`}
          aria-current={active === hash ? 'page' : undefined}
          className={active === hash ? 'nav-link selected' : 'nav-link'}>
          <Icon size={17}/><span>{label}</span>
        </a>)}
      </nav>
      <div className="sidebar-bottom">
        <a className="nav-link" href="/docs" target="_blank" rel="noreferrer"><Terminal size={17}/>
          <span>API reference</span><ArrowUpRight className="ml-auto" size={13}/></a>
        <div className="workspace-status"><i className={healthy ? 'dot green' : 'dot muted'}/>
          <div><strong>Local workspace</strong><small>{!loaded ? 'Connecting' : healthy ? 'API connected' : 'API unavailable'}</small></div>
        </div>
      </div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="crumb"><span>Workspace</span><span>/</span><strong>{heading}</strong></div>
        <a href="#new" className="button primary"><Plus size={16}/>New session</a>
      </header>
      <main>
        {error && <div role="alert" className="notice"><Activity size={16}/>{error}
          <button onClick={refresh} className="text-button ml-auto">Retry</button></div>}
        {runId ? <LiveRun key={runId} id={runId} onFinished={refresh}/> :
          section === 'new' ? <RunForm onCreated={run => { window.location.hash = `run/${run.id}` }}/> :
          section === 'sessions' ? <><PageTitle title="Testing sessions" subtitle="Browse live and completed browser runs."/>
            <SessionTable runs={runs}/></> :
          section === 'findings' ? <FindingList findings={runs.flatMap(run =>
            (run.report?.findings || []).map(finding => ({finding, runId: run.id})))}/> :
          section === 'coverage' ? <Analytics runs={runs} metrics={metrics}/> :
          section === 'evaluation' ? <EvaluationPage/> :
          <Overview runs={runs} metrics={metrics} loaded={loaded}/>}
      </main>
    </div>
  </div>
}

export function PageTitle({ title, subtitle, back, action }: {
  title: string; subtitle: string; back?: string; action?: ReactNode
}) {
  return <div className="page-title">
    {back && <a href={back} className="back"><ArrowLeft size={15}/>Testing sessions</a>}
    <div className="title-row"><div><h1>{title}</h1>{subtitle && <p>{subtitle}</p>}</div>{action}</div>
  </div>
}

export function Panel({title, subtitle, icon: Icon, right, children}: {
  title: string; subtitle?: string; icon?: LucideIcon; right?: ReactNode; children: ReactNode
}) {
  return <section className="panel"><div className="panel-head">
    <div className="panel-title">{Icon && <Icon size={17}/>}<div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div></div>
    {right}
  </div>{children}</section>
}

export function Empty({icon: Icon, title, children}: {icon: LucideIcon; title: string; children?: ReactNode}) {
  return <div className="empty"><span className="empty-icon"><Icon size={23}/></span>
    <strong>{title}</strong>{children && <p>{children}</p>}</div>
}

export function Badge({value}: {value: string}) {
  return <span className={`badge badge-${value}`}><i className="dot"/>{pretty(value)}</span>
}

function Stat({ label, value, icon: Icon, style }: {label: string; value: string | number; icon: LucideIcon; style: string}) {
  return <div className="stat"><span className={`stat-icon ${style}`}><Icon size={18}/></span>
    <div><p>{label}</p><strong>{value}</strong></div></div>
}

function Overview({runs, metrics, loaded}: {runs: Run[]; metrics?: Metrics; loaded: boolean}) {
  const total = metrics && Object.values(metrics.runs).reduce((sum, item) => sum + item, 0)
  const pending = metrics ? (metrics.bugs.suspected || 0) + (metrics.bugs.inconclusive || 0) : '—'
  return <>
    <PageTitle title="Overview" subtitle="Track browser runs, verification results, and model usage."/>
    <section className="overview-banner">
      <div className="overview-content"><div className="overview-icon"><Workflow size={20}/></div>
        <h2>Start a browser test</h2><p>Choose an authorized target, then follow the run as GhostQA explores and collects evidence.</p>
        <a href="#new" className="button primary"><Play size={15}/>Configure a run<ArrowRight size={15}/></a>
      </div>
      <div className="banner-art" aria-hidden="true"><div className="art-grid"/>
        <div className="art-orbit orbit-outer"/><div className="art-orbit orbit-inner"/>
        <div className="art-center"><Ghost size={42} strokeWidth={1.2}/></div>
        <div className="art-node node-a"><Globe2 size={16}/></div>
        <div className="art-node node-b"><CircleCheck size={16}/></div>
        <div className="art-node node-c"><Terminal size={16}/></div>
      </div>
    </section>
    <div className="stats-grid">
      <Stat label="Total runs" value={total ?? '—'} icon={Layers3} style="violet"/>
      <Stat label="Completed runs" value={metrics ? metrics.runs.completed || 0 : '—'} icon={CircleCheck} style="green"/>
      <Stat label="Confirmed bugs" value={metrics ? metrics.bugs.confirmed || 0 : '—'} icon={Bug} style="rose"/>
      <Stat label="Pending verification" value={pending} icon={CircleDot} style="amber"/>
      <Stat label="Average run time" value={duration(metrics?.avg_seconds == null ? undefined : metrics.avg_seconds * 1000)} icon={Timer} style="blue"/>
    </div>
    <div className="overview-grid">
      <Panel title="Recent sessions" subtitle="Latest testing activity" icon={History}
        right={<a className="text-button" href="#sessions">View all <ArrowRight size={14}/></a>}>
        {loaded ? <SessionRows runs={runs.slice(0, 6)}/> : <div className="panel-pad muted-text">Loading sessions…</div>}
      </Panel>
      <Panel title="Model activity" subtitle="Requests and tokens across runs" icon={Activity}>
        <ModelUsage metrics={metrics}/>
      </Panel>
    </div>
  </>
}

function SessionRows({runs}: {runs: Run[]}) {
  if (!runs.length) return <Empty icon={Monitor} title="No sessions yet">New sessions will appear here as soon as they start.</Empty>
  return <div className="session-list">{runs.map(run =>
    <a className="session-row" href={`#run/${run.id}`} key={run.id}>
      <span className="row-icon"><Globe2 size={16}/></span>
      <div className="row-main"><strong>{run.config.url}</strong><small>{date(run.created_at)} · {run.config.mode}</small></div>
      <Badge value={run.status}/><ArrowRight className="row-arrow" size={15}/>
    </a>)}</div>
}

function SessionTable({runs}: {runs: Run[]}) {
  const [filter, setFilter] = useState('')
  const [status, setStatus] = useState('')
  const filtered = runs.filter(run => run.config.url.toLowerCase().includes(filter.toLowerCase()) &&
    (!status || run.status === status))
  return <Panel title="Run history" subtitle={`${runs.length} recent sessions`} icon={History}>
    <div className="filters"><SearchInput value={filter} change={setFilter} placeholder="Search target URLs"/>
      <select aria-label="Run status" value={status} onChange={e => setStatus(e.target.value)}>
        <option value="">All statuses</option>{[...terminal, 'running', 'queued', 'awaiting_approval'].map(item =>
          <option key={item} value={item}>{pretty(item)}</option>)}
      </select></div>
    <SessionRows runs={filtered}/>
  </Panel>
}

function SearchInput({value, change, placeholder}: {value: string; change: (v: string) => void; placeholder: string}) {
  return <label className="search"><Search size={16}/><input aria-label={placeholder} placeholder={placeholder}
    value={value} onChange={e => change(e.target.value)}/></label>
}

export function FindingList({ findings, embedded = false }: {
  findings: {runId: string; finding: Finding}[]; embedded?: boolean
}) {
  const [query, setQuery] = useState('')
  const [severity, setSeverity] = useState('')
  const [status, setStatus] = useState('')
  const [selected, setSelected] = useState<string>()
  const filtered = findings.filter(({finding}) =>
    (!severity || finding.severity === severity) && (!status || finding.status === status) &&
    `${finding.title} ${finding.page} ${finding.actual}`.toLowerCase().includes(query.toLowerCase()))
  const detail = filtered.find(({finding}) => finding.id === selected)
  return <>
    {!embedded && <PageTitle title="Bug reports" subtitle="Review outcomes, reproduction steps, and captured evidence."/>}
    <Panel title={embedded ? 'Findings' : 'All findings'} subtitle={`${filtered.length} ${filtered.length === 1 ? 'result' : 'results'}`} icon={Bug}>
      <div className="filters"><SearchInput value={query} change={setQuery} placeholder="Search findings"/>
        <select aria-label="Severity" value={severity} onChange={e => setSeverity(e.target.value)}>
          <option value="">All severities</option>{['high', 'medium', 'low'].map(item =>
            <option key={item}>{item}</option>)}
        </select>
        <select aria-label="Verification status" value={status} onChange={e => setStatus(e.target.value)}>
          <option value="">All verification statuses</option>
          {['confirmed', 'suspected', 'inconclusive', 'rejected'].map(item => <option key={item}>{item}</option>)}
        </select></div>
      {filtered.length ? filtered.map(({finding}) =>
        <button className="session-row finding-row" key={finding.id} onClick={() => setSelected(finding.id)}
          aria-expanded={selected === finding.id}>
          <span className="row-icon"><Bug size={16}/></span><div className="row-main"><strong>{finding.title}</strong>
            <small>{finding.page} · {finding.viewport}</small></div>
          <Badge value={finding.severity}/><Badge value={finding.status}/>
        </button>) : <Empty icon={Bug} title="No matching findings">Findings appear here when the agent records a result.</Empty>}
    </Panel>
    {detail && <FindingDetail key={detail.finding.id} {...detail}/>}
  </>
}

function downloadJson(name: string, data: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: 'application/json'}))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = name
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function FindingDetail({finding, runId}: {finding: Finding; runId: string}) {
  return <Panel title={finding.title} subtitle={finding.page} icon={Bug} right={
    <button className="button secondary" onClick={() => downloadJson(`finding-${finding.id}.json`, finding)}>
      <ArrowDownToLine size={15}/>Download</button>}>
    <div className="panel-pad analysis-detail">
      <div className="compare"><div><h3>Expected</h3><p>{finding.expected}</p></div>
        <div><h3>Actual</h3><p>{finding.actual}</p></div></div>
      <div><Badge value={finding.status}/> <Badge value={finding.severity}/> <span className="muted-text">
        {finding.browser} · {finding.viewport} · {date(finding.timestamp)} · confidence {finding.confidence}</span></div>
      {finding.oracle && <p>Expectation source · {finding.oracle}</p>}
      <div><h3>Steps to reproduce</h3><ol>{finding.steps.map((step, index) => <li key={index}>{step}</li>)}</ol></div>
      <details><summary>Reproduction attempts</summary><pre>{JSON.stringify(finding.attempts, null, 2)}</pre></details>
      {finding.screenshot && <a href={artifact(runId, finding.screenshot)} target="_blank" rel="noreferrer">
        <img className="finding-image" src={artifact(runId, finding.screenshot)} alt="Observed Chromium screenshot"/></a>}
      <details><summary>Console and network evidence</summary>
        <pre>{JSON.stringify({console: finding.console, network: finding.network}, null, 2)}</pre>
      </details>
      {finding.regression && <div>
        <details><summary>Preview Playwright test</summary><pre>{finding.regression.source}</pre></details>
        <a className="button secondary mt-3" href={`/api/runs/${runId}/regression-tests/${finding.id}`}>
          <ArrowDownToLine size={15}/>Playwright test · {finding.regression.validation}</a>
      </div>}
    </div>
  </Panel>
}

function ModelUsage({metrics}: {metrics?: Metrics}) {
  const entries = Object.entries(metrics?.model_usage || {})
  return entries.length ? <div className="panel-pad model-list">{entries.map(([model, usage]) =>
    <div className="model-row" key={model}><span className="row-icon"><Activity size={15}/></span>
      <div className="row-main"><strong>{model}</strong><small>{usage.tokens.toLocaleString()} tokens · {usage.errors} errors</small></div>
      <span className="mono">{usage.requests}</span></div>)}</div> :
    <Empty icon={Activity} title="No model requests recorded">Usage appears after an inference request.</Empty>
}

export function CoverageDetail({coverage}: {coverage: Coverage}) {
  const ratio = coverage.discovered.length ? Math.round(coverage.visited.length / coverage.discovered.length * 100) : 0
  return <div className="panel-pad analysis-detail">
    <div className="compare">
      <div><h3>Visited / discovered</h3><p>{coverage.visited.length} / {coverage.discovered.length} pages</p>
        <progress max="100" value={ratio}/><small>Coverage of discovered pages · {ratio}%</small></div>
      <div><h3>Scenarios completed</h3><p>{coverage.completed} of {coverage.scenarios.length} planned</p>
        <small>{coverage.attempted} attempted · {coverage.steps} actions</small></div>
    </div>
    <details><summary>Discovered pages</summary><ul>{coverage.discovered.map(url =>
      <li key={url}>{url} {coverage.visited.includes(url) ? '· visited' : '· pending'}</li>)}</ul></details>
    <details><summary>Scenarios</summary><ul>{coverage.scenarios.map((item, index) =>
      <li key={index}>{item.title} · {item.viewport} · {item.status}</li>)}</ul></details>
  </div>
}

function Analytics({runs, metrics}: {runs: Run[]; metrics?: Metrics}) {
  const completed = runs.filter(run => run.report?.coverage)
  const data = Object.entries(metrics?.severity || {}).map(([severity, count]) => ({severity, count}))
  const [id, setId] = useState('')
  const coverage = (completed.find(run => run.id === id) || completed[0])?.report?.coverage
  return <><PageTitle title="Coverage & analytics" subtitle="Explore discovered-page coverage, bug severity, and inference usage."/>
    <div className="overview-grid">
      <Panel title="Page and scenario coverage" icon={Globe2}>
        {coverage ? <><div className="filters"><select aria-label="Coverage run" value={id || completed[0]?.id}
          onChange={e => setId(e.target.value)}>{completed.map(run => <option key={run.id} value={run.id}>
            {run.config.url} · {date(run.created_at)}</option>)}</select></div><CoverageDetail coverage={coverage}/></> :
          <Empty icon={Globe2} title="No coverage records">Start a session to measure discovered pages.</Empty>}
      </Panel>
      <Panel title="Bugs by severity" icon={Bug}>
        {data.length ? <div className="chart"><ResponsiveContainer width="100%" height={230}>
          <BarChart data={data}><CartesianGrid stroke="#272e3e" vertical={false}/>
            <XAxis dataKey="severity" stroke="#93a0b6"/><YAxis allowDecimals={false} stroke="#93a0b6"/>
            <Tooltip contentStyle={{background: '#171c28', border: '1px solid #32394a'}}/>
            <Bar dataKey="count" fill="#a99af8" radius={[4, 4, 0, 0]}/></BarChart>
        </ResponsiveContainer></div> : <Empty icon={Bug} title="No severity data"/>}
      </Panel>
    </div>
    <Panel title="Model usage" subtitle={`Average run duration · ${duration(metrics?.avg_seconds == null ? undefined : metrics.avg_seconds * 1000)}`} icon={Activity}>
      <ModelUsage metrics={metrics}/></Panel>
  </>
}

function EvaluationPage() {
  const [result, setResult] = useState<Evaluation>()
  const [error, setError] = useState('')
  useEffect(() => { api.evaluation().then(setResult).catch(e => setError(e.message)) }, [])
  return <><PageTitle title="Evaluation" subtitle="Compare the testing approaches using measured benchmark outcomes."/>
    <Panel title="Benchmark results" icon={FlaskConical}
      subtitle={result?.generated_at ? `${result.scenario_count} scenarios · ${date(result.generated_at)}` : undefined}
      right={result?.available && <button className="button secondary" onClick={() => downloadJson('evaluation.json', result)}>
        <ArrowDownToLine size={15}/>Download JSON</button>}>
      {result?.available ? <div className="comparison-grid panel-pad">{result.approaches?.map(item =>
        <div className="compare-card" key={item.name}><h3>{item.name}</h3><Badge value={item.status}/>
          <p>{item.inference}</p>{item.reason && <p className="muted-text">{item.reason}</p>}
          {item.metrics && <dl>{Object.entries(item.metrics).map(([key, value]) =>
            <div key={key}><dt>{pretty(key)}</dt><dd>{value === null ? '—' : value.toLocaleString()}</dd></div>)}</dl>}
        </div>)}</div> : <Empty icon={FlaskConical} title={error || (result ? 'No benchmark report found' : 'Loading results…')}/>}
    </Panel>
  </>
}

export { downloadJson }
