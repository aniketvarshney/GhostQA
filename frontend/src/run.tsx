import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import {
  Activity, ArrowDownToLine, Bug, CircleDot, ClipboardList, Globe2, Monitor,
  Play, ShieldCheck, Square, Terminal, Workflow,
} from 'lucide-react'
import { api, artifact, duration, pretty, terminal, time } from './api'
import type { Finding, QAEvent, Run } from './api'
import { Badge, CoverageDetail, downloadJson, Empty, FindingList, PageTitle, Panel } from './app'

const categories = ['functional', 'authentication', 'errors', 'responsive', 'exploratory']
const viewports = ['desktop', 'tablet', 'mobile'] as const
const defaultSizes = {desktop: [1440, 900], tablet: [768, 1024], mobile: [390, 844]}

export function RunForm({onCreated}: {onCreated: (run: Run) => void}) {
  return import.meta.env.VITE_GHOSTQA_DEMO === 'true' ?
    <WorkshopRunForm onCreated={onCreated}/> : <CustomRunForm onCreated={onCreated}/>
}

function WorkshopRunForm({onCreated}: {onCreated: (run: Run) => void}) {
  const [mode, setMode] = useState('deterministic')
  const [error, setError] = useState('')
  const [working, setWorking] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setWorking(true)
    try {
      onCreated(await api.submit({
        url: 'http://127.0.0.1:8765/case/guide', authorized: true, mode,
      }))
    } catch (error) {
      setError(error instanceof Error ? error.message : 'Could not start the demo')
    } finally {
      setWorking(false)
    }
  }

  return <><PageTitle title="Run the Workshop demo" subtitle="Check whether the setup guide opens." back="#sessions"/>
    <Panel title="Workshop setup guide" icon={Globe2}>
      <form className="panel-pad form-fields" onSubmit={submit}>
        {import.meta.env.VITE_GHOSTQA_DEMO_AI === 'true' &&
          <label>Execution mode<select value={mode} onChange={e => setMode(e.target.value)}>
            <option value="deterministic">Deterministic browser checks</option>
            <option value="routed">LangGraph with GPT-OSS model routing</option>
          </select></label>}
        {error && <p className="field-error" role="alert">{error}</p>}
        <button type="submit" className="button primary" disabled={working}>
          <Play size={16}/>{working ? 'Starting…' : 'Run demo test'}
        </button>
      </form>
    </Panel>
  </>
}

function CustomRunForm({onCreated}: {onCreated: (run: Run) => void}) {
  const [error, setError] = useState('')
  const [working, setWorking] = useState(false)
  const [auth, setAuth] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const value = (key: string) => String(data.get(key) || '')
    const scope = value('scope').split(/[,\s]+/).filter(Boolean)
    const sizes = Object.fromEntries(viewports.flatMap(item => {
      const width = value(item + '-width')
      const height = value(item + '-height')
      return width && height ? [[item, {width: Number(width), height: Number(height)}]] : []
    }))
    const username = value('username')
    const password = value('password')
    clearPassword(event.currentTarget)
    setError('')
    setWorking(true)
    try {
      const run = await api.submit({
        url: value('url'), objective: value('objective'), scope, mode: value('mode'),
        categories: data.getAll('categories'), viewports: data.getAll('viewports'), viewport_sizes: sizes,
        max_steps: Number(value('steps')), max_seconds: Number(value('seconds')),
        max_depth: Number(value('depth')), authorized: data.has('authorized'),
        ...(username || password ? {credentials: {username, password}} : {}),
      })
      onCreated(run)
    } catch (error) {
      setError(error instanceof Error ? error.message : 'Could not start the run')
    } finally {
      setWorking(false)
    }
  }

  return <><PageTitle title="New testing session" subtitle="Set the target, test objectives, and limits for this run." back="#sessions"/>
    <form onSubmit={submit} className="form-layout">
      <div className="form-column">
        <Panel title="Target and objective" icon={Globe2}>
          <div className="panel-pad form-fields">
            <label>Website URL<input name="url" type="url" required placeholder="http://127.0.0.1:8765" maxLength={500}/></label>
            <label>Testing objective <span>Optional</span><textarea name="objective" rows={4} maxLength={1600}
              placeholder="Explore the setup guides and check that advertised pages load."/></label>
            <label>Additional origins <span>Optional</span><input name="scope" placeholder="https://staging.example.com"/>
              <small>Enter exact origins separated by spaces or commas. The server allowlist also applies.</small></label>
          </div>
        </Panel>
        <Panel title="Testing options" icon={ClipboardList}>
          <div className="panel-pad form-fields">
            <label>Execution mode<select name="mode" defaultValue="deterministic">
              <option value="deterministic">Deterministic browser checks</option>
              <option value="single">Single GPT-OSS model</option>
              <option value="routed">LangGraph with GPT-OSS model routing</option>
            </select><small>GPT-OSS options require a configured Groq API key.</small></label>
            <fieldset><legend>Categories</legend><div className="choices">{categories.map(item =>
              <label className="choice" key={item}><input type="checkbox" name="categories" value={item}
                defaultChecked={item !== 'authentication'} onChange={item === 'authentication' ? e => setAuth(e.target.checked) : undefined}/>{pretty(item)}</label>)}</div></fieldset>
            <fieldset><legend>Viewports</legend><div className="choices">{viewports.map(item =>
              <label className="choice" key={item}><input type="checkbox" name="viewports" value={item}
                defaultChecked={item === 'desktop'}/>{pretty(item)}</label>)}</div></fieldset>
            <details className="viewport-settings"><summary>Custom viewport sizes</summary>
              <div className="form-fields">{viewports.map(item => <div className="form-fields two-fields" key={item}>
                <label>{pretty(item)} width<input name={item + '-width'} type="number" min={240} max={2560}
                  defaultValue={defaultSizes[item][0]}/></label>
                <label>{pretty(item)} height<input name={item + '-height'} type="number" min={240} max={1800}
                  defaultValue={defaultSizes[item][1]}/></label>
              </div>)}</div>
            </details>
            {auth && <fieldset><legend>Sandbox credentials (optional)</legend>
              <div className="form-fields two-fields"><label>Username<input name="username" autoComplete="off"/></label>
                <label>Password<input name="password" type="password" autoComplete="new-password"/></label></div>
              <small>Credentials are used in the browser and kept in memory for this run.</small></fieldset>}
          </div>
        </Panel>
      </div>
      <div className="form-column">
        <Panel title="Execution limits" icon={Workflow}>
          <div className="panel-pad form-fields">
            <label>Maximum actions<input name="steps" type="number" min={1} max={80} defaultValue={18} required/></label>
            <label>Time limit (seconds)<input name="seconds" type="number" min={10} max={600} defaultValue={100} required/></label>
            <label>Exploration depth<input name="depth" type="number" min={0} max={8} defaultValue={3} required/></label>
          </div>
        </Panel>
        <Panel title="Authorization" icon={ShieldCheck}>
          <div className="panel-pad form-fields">
            <label className="auth-check"><input name="authorized" type="checkbox" required/>
              <span>I own this target or have permission to test every origin in scope.</span></label>
            {error && <p className="field-error" role="alert">{error}</p>}
            <button type="submit" className="button primary" disabled={working}><Play size={16}/>
              {working ? 'Starting…' : 'Start testing'}</button>
          </div>
        </Panel>
      </div>
    </form>
  </>
}

function clearPassword(form: HTMLFormElement) {
  const password = form.elements.namedItem('password')
  if (password instanceof HTMLInputElement) password.value = ''
}

function eventLabel(event: QAEvent) {
  const d = event.detail
  switch (event.kind) {
    case 'status': return pretty(d.status || 'status update')
    case 'observation': return d.title || 'Page observed'
    case 'action': return `${pretty(d.tool || 'action')}${d.label ? ' · ' + d.label : ''}`
    case 'model': return d.model || 'Model request'
    case 'model_wait': return `Groq cooldown · ${d.wait_seconds}s`
    case 'candidate': return 'Potential finding recorded'
    case 'finding': return d.title || 'Finding verified'
    case 'approval': return `Approval required · ${d.label || 'browser action'}`
    case 'approval_resolved': return 'Approval resolved'
    case 'finished': return `Run ${d.status || 'finished'}`
    case 'plan': return 'Testing plan recorded'
    default: return pretty(event.kind)
  }
}

export function LiveRun({id, onFinished}: {id: string; onFinished: () => void}) {
  const [run, setRun] = useState<Run>()
  const [events, setEvents] = useState<QAEvent[]>([])
  const [error, setError] = useState('')
  const [connection, setConnection] = useState('Connecting')
  const [busy, setBusy] = useState(false)
  const [tab, setTab] = useState('Live run')

  useEffect(() => {
    let active = true
    const sse = new EventSource(`/api/runs/${id}/events`)
    api.run(id).then(item => { if (active) setRun(item) }).catch(e => { if (active) setError(e.message) })
    sse.onopen = () => setConnection('Connected')
    sse.onerror = () => setConnection('Reconnecting')
    sse.onmessage = message => {
      const item = JSON.parse(message.data) as QAEvent
      setEvents(existing => existing.some(event => event.id === item.id) ? existing : [...existing, item])
      if (item.kind === 'finished') {
        sse.close()
        setConnection('Finished')
        api.run(id).then(current => { if (active) setRun(current) }).catch(e => { if (active) setError(e.message) })
      }
    }
    return () => { active = false; sse.close() }
  }, [id])

  const statusEvent = events.findLast(event => event.kind === 'status' || event.kind === 'finished')
  const status = statusEvent?.detail.status || run?.status || 'queued'

  useEffect(() => {
    if (terminal.has(status)) onFinished()
    // The completion signal is the status transition, not a parent render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status])

  const observation = events.findLast(event => event.kind === 'observation')?.detail
  const screenshot = events.findLast(event => event.kind === 'observation' && event.detail.screenshot)?.detail
  const step = events.findLast(event => event.kind === 'action')?.detail.step || 0
  const modelEvents = events.filter(event => event.kind === 'model')
  const throttled = modelEvents.filter(event => event.detail.error === 'HTTP 429').length
  const tokens = modelEvents.reduce((total, event) => total + (event.detail.total_tokens || 0), 0)
  const approvalRequest = events.findLast(event => event.kind === 'approval' || event.kind === 'approval_resolved')
  const isApprovalPending = status === 'awaiting_approval' && approvalRequest?.kind === 'approval'
  const discoveries = observation?.discovered || []
  const visits = observation?.visited || []
  const liveFindings = Object.values(Object.fromEntries(events.filter(event => event.kind === 'finding')
    .map(event => {
      const finding = event.detail as unknown as Finding
      return [finding.id, finding]
    })))
  const findings = run?.report?.findings || liveFindings

  async function command(execute: () => Promise<unknown>) {
    setBusy(true)
    setError('')
    try { await execute() }
    catch (error) { setError(error instanceof Error ? error.message : 'Request failed') }
    finally { setBusy(false) }
  }

  return <>
    <PageTitle title={run?.config.url || 'Testing session'} subtitle={run?.config.objective || 'Browser execution and captured results.'}
      back="#sessions" action={<div className="title-actions"><Badge value={status}/>
        {!terminal.has(status) && <button className="button secondary" disabled={busy} onClick={() => void command(() => api.cancel(id))}>
          <Square size={14}/>Cancel run</button>}
        {run?.report && <button className="button secondary" onClick={() => downloadJson(`ghostqa-${id}.json`, run.report)}>
          <ArrowDownToLine size={15}/>Download report</button>}</div>}/>
    {error && <div className="notice" role="alert">{error}</div>}
    {run?.report?.reason && <div className="notice"><CircleDot size={15}/>{run.report.reason}</div>}
    {isApprovalPending && <div className="notice approval"><ShieldCheck size={20}/>
      <div><strong>Approve browser action</strong><p>{approvalRequest.detail.label} · {approvalRequest.detail.url}</p></div>
      <button className="button secondary ml-auto" disabled={busy} onClick={() =>
        void command(() => api.approve(id, approvalRequest.detail.approval_id!, false))}>Decline</button>
      <button className="button primary" disabled={busy} onClick={() =>
        void command(() => api.approve(id, approvalRequest.detail.approval_id!, true))}>Approve once</button>
    </div>}
    <div className="tabs" aria-label="Run views">{['Live run', 'Findings', 'Coverage'].map(label =>
      <button key={label} aria-pressed={tab === label} onClick={() => setTab(label)}>{label}
        {label === 'Findings' && <span>{findings.length}</span>}</button>)}</div>
    {tab === 'Findings' ? <FindingList embedded findings={findings.map(finding => ({finding, runId: id}))}/> :
      tab === 'Coverage' ? <Panel title="Run coverage" icon={Globe2}>
        {run?.report?.coverage ? <CoverageDetail coverage={run.report.coverage}/> :
          <div className="panel-pad"><p>{visits.length} visited / {discoveries.length} discovered</p>
            <ul>{discoveries.map(url => <li key={url}>{url}</li>)}</ul></div>}
      </Panel> :
      <div className="live-grid">
        <Panel title="Chromium capture" icon={Monitor}
          right={<span className="muted-text">{observation?.viewport || 'Waiting for browser'}</span>}>
          <div className="browser-location"><Globe2 size={14}/><span>{observation?.url || run?.config.url || 'Waiting for target'}</span></div>
          {screenshot?.screenshot ? <img className="live-image" src={artifact(id, screenshot.screenshot)}
            alt={`Latest Chromium capture of ${screenshot.title || screenshot.url}`}/> :
            <Empty icon={Monitor} title="No screenshot captured">Screenshots are suppressed during credential runs.</Empty>}
        </Panel>
        <Panel title="Execution summary" icon={Activity}>
          <div className="panel-pad form-fields">
            <div><h3>Current objective</h3><p>{observation?.goal || run?.config.objective || 'Explore the target'}</p></div>
            <div><h3>Action budget</h3><progress max={run?.config.max_steps || 1} value={step}/>
              <p>{step} / {run?.config.max_steps || '—'} actions</p></div>
            <dl className="data-list">
              <div><dt>Pages visited / discovered</dt><dd>{visits.length} / {discoveries.length}</dd></div>
              <div><dt>Potential findings observed</dt><dd>{events.filter(e => e.kind === 'candidate').length}</dd></div>
              <div><dt>Confirmed findings</dt><dd>{findings.filter(item => item.status === 'confirmed').length}</dd></div>
              <div><dt>Model requests</dt><dd>{modelEvents.length}</dd></div>
              {throttled > 0 && <div><dt>Rate-limited requests</dt><dd>{throttled}</dd></div>}
              <div><dt>Reported tokens</dt><dd>{tokens.toLocaleString()}</dd></div>
              <div><dt>Execution time</dt><dd>{duration(run?.report?.duration_ms)}</dd></div>
            </dl>
          </div>
        </Panel>
        <div className="span-two"><Panel title="Event timeline" subtitle={connection} icon={Terminal}>
          {events.length ? <ol className="timeline">{[...events].reverse().map(event =>
            <li key={event.id}><time>{time(event.timestamp)}</time>
              <span className={event.detail.ok === false ? 'timeline-point bad' : 'timeline-point'}/>
              <div><strong>{eventLabel(event)}</strong>{(event.detail.error || event.detail.url || event.detail.reason) &&
                <p>{event.detail.error || event.detail.url || event.detail.reason}</p>}</div>
              {event.detail.duration_ms !== undefined && <span className="mono muted-text">{event.detail.duration_ms} ms</span>}
            </li>)}</ol> : <Empty icon={Terminal} title="Waiting for execution events"/>}
        </Panel></div>
        <div className="span-two"><Panel title="Observed findings" icon={Bug}>
          {findings.length ? <div className="panel-pad model-list">{findings.map(finding =>
            <button className="text-button finding-link" key={finding.id} onClick={() => setTab('Findings')}>
              <span>{finding.title}</span><Badge value={finding.status}/></button>)}</div> :
            <Empty icon={Bug} title="No findings recorded"/>}
        </Panel></div>
      </div>}
  </>
}
