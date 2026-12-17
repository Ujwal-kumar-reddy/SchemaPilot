import { ArrowDown, ArrowRight, Braces, GitCompareArrows, Network, ScanLine } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Brand } from '../components/Brand'
import { SchemaPreview } from '../components/SchemaPreview'
import { ThemeButton } from '../components/Theme'

const capabilities = [
  {
    icon: Network,
    title: 'Explore the schema',
    body: 'Inspect tables, constraints, and the relationships that connect them.',
  },
  {
    icon: GitCompareArrows,
    title: 'Compare versions',
    body: 'Trace changes to columns, indexes, and constraints across two schema versions.',
  },
  {
    icon: ScanLine,
    title: 'Review migration risk',
    body: 'Use rule findings and evaluated model predictions to guide a human review.',
  },
]

export function Landing() {
  return (
    <>
      <header className="site-header">
        <div className="site-width header-inner">
          <Brand />
          <nav className="site-nav" aria-label="Main">
            <a href="#capabilities">Capabilities</a>
            <a href="#workflow">Workflow</a>
            <a href="#technology">Technology</a>
          </nav>
          <div className="header-actions">
            <ThemeButton />
            <Link className="button button-primary header-cta" to="/workspace">
              <span>Workspace</span><ArrowRight size={15} aria-hidden="true" />
            </Link>
          </div>
        </div>
      </header>

      <main id="main-content" tabIndex={-1}>
        <section className="hero-section">
          <div className="site-width hero-layout">
            <div className="hero-copy">
              <p className="eyebrow"><span aria-hidden="true" /> Database migration intelligence</p>
              <h1>Understand database changes <em>before you ship.</em></h1>
              <p className="hero-description">
                SchemaPilot brings schema comparisons, dependency maps, and migration risk signals
                into one review workflow.
              </p>
              <div className="hero-actions">
                <Link className="button button-primary" to="/workspace">
                  Open workspace <ArrowRight size={18} aria-hidden="true" />
                </Link>
                <a className="button button-outline" href="#workflow">
                  How it works <ArrowDown size={16} aria-hidden="true" />
                </a>
              </div>
              <Link className="demo-entry" to="/workspace#demo">Try the fictional migration demo <ArrowRight size={15} aria-hidden="true" /></Link>
              <p className="hero-note">The initial workspace is available. Migration analysis is in development.</p>
            </div>

            <SchemaPreview />
          </div>
        </section>

        <section className="capabilities-section" id="capabilities">
          <div className="site-width">
            <header className="section-heading">
              <p className="section-kicker">Planned capabilities</p>
              <h2>What you’ll review before a migration</h2>
            </header>
            <div className="capability-grid">
              {capabilities.map(({ icon: Icon, title, body }) => (
                <article className="capability-card" key={title}>
                  <span className="feature-icon"><Icon size={21} aria-hidden="true" /></span>
                  <h3>{title}</h3>
                  <p>{body}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="workflow-section site-width" id="workflow">
          <header className="section-heading">
            <p className="section-kicker">Planned workflow</p>
            <h2>From schema files to review</h2>
          </header>
          <ol className="workflow-list">
            <li><strong>Provide two versions.</strong> Upload PostgreSQL schema files or connect a repository.</li>
            <li><strong>Inspect the change.</strong> Compare database objects and trace downstream dependencies.</li>
            <li><strong>Review the evidence.</strong> Examine findings and validate migration and rollback drafts before deployment.</li>
          </ol>
        </section>

        <section className="technology-section" id="technology">
          <div className="site-width technology-layout">
            <div>
              <p className="section-kicker"><Braces size={16} aria-hidden="true" /> Technology</p>
              <h2>The foundation</h2>
              <p>React and TypeScript power the workspace. FastAPI exposes the service contracts, and PostgreSQL is configured for application metadata.</p>
            </div>
            <ul aria-label="Foundation stack">
              {['React', 'TypeScript', 'FastAPI', 'PostgreSQL', 'Docker'].map((name) => <li key={name}>{name}</li>)}
            </ul>
          </div>
        </section>
      </main>

      <footer className="site-width site-footer">
        <Brand />
        <Link to="/workspace">Open workspace <ArrowRight size={16} aria-hidden="true" /></Link>
      </footer>
    </>
  )
}
