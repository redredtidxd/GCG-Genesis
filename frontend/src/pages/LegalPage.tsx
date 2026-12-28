import { Link } from 'react-router-dom';
import { ArrowLeft, FileText, ShieldCheck } from 'lucide-react';

import { Logo, LogoMark } from '@/components/ui/Logo';

type LegalKind = 'privacy' | 'terms';

const PENDING_CONFIRMATIONS = [
  'Legal entity name, registered address, tax identification number and jurisdiction.',
  'A monitored contact email address for privacy and service questions.',
  'Final data retention periods for server logs and encrypted backups.',
];

function PendingNotice() {
  return (
    <section
      aria-labelledby="pending-legal-heading"
      className="rounded-lg border border-warning/30 bg-warning-soft/15 p-4"
    >
      <h2 id="pending-legal-heading" className="flex items-center gap-2 text-[12.5px] font-medium text-warning-bright">
        <FileText size={14} aria-hidden="true" />
        Legal details pending confirmation before publication
      </h2>
      <p className="mt-1.5 text-[12px] leading-5 text-subtle">
        Genesis does not invent a legal entity, address, registration number, or contact mailbox.
        The operator of this deployment must confirm and update the following before promoting these
        pages publicly:
      </p>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-[11.5px] leading-5 text-muted">
        {PENDING_CONFIRMATIONS.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </section>
  );
}

function LegalFooter({ kind }: { kind: LegalKind }) {
  return (
    <footer className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5 text-[11.5px] text-faint">
      <span>© 2026 The GCG Company · GCG Genesis v0.9.1</span>
      <nav className="flex flex-wrap items-center gap-4" aria-label="Legal pages">
        <Link
          to={kind === 'privacy' ? '/privacy' : '/terms'}
          className="text-accent-bright underline decoration-[#3a4260] underline-offset-2 hover:text-ink"
          aria-current={kind === 'privacy' ? 'page' : undefined}
        >
          Privacy Policy
        </Link>
        <Link
          to={kind === 'terms' ? '/terms' : '/privacy'}
          className="text-accent-bright underline decoration-[#3a4260] underline-offset-2 hover:text-ink"
          aria-current={kind === 'terms' ? 'page' : undefined}
        >
          Terms of Service
        </Link>
        <Link to="/" className="text-muted hover:text-ink">
          Sign in
        </Link>
      </nav>
    </footer>
  );
}

function PrivacyContent() {
  return (
    <>
      <p className="eyebrow">Legal · Privacy</p>
      <h1 className="mt-2 text-[28px] font-semibold leading-tight tracking-[-0.025em] text-ink">
        Privacy Policy
      </h1>
      <p className="mt-2 text-[12px] text-faint">Last updated: 28 December 2026</p>
      <p className="mt-4 text-[13px] leading-6 text-muted">
        This policy explains what GCG Genesis ("Genesis", "we", "the service") collects, how it uses
        that information, and the choices you have. Genesis is a self-hosted or operator-run AI model
        development and training studio. The operator of the Genesis deployment you use is responsible
        for the service and for answering privacy requests.
      </p>

      <PendingNotice />

      <section aria-labelledby="privacy-collect-heading">
        <h2 id="privacy-collect-heading" className="mt-8 text-[16px] font-semibold text-ink">
          1. Information Genesis collects
        </h2>
        <div className="mt-3 overflow-x-auto rounded-md border border-line">
          <table className="w-full min-w-[620px] text-left text-[12px]">
            <thead className="border-b border-line bg-raised text-[10.5px] uppercase tracking-[0.08em] text-faint">
              <tr>
                <th className="px-3.5 py-2.5 font-medium">Data</th>
                <th className="px-3.5 py-2.5 font-medium">Why it is stored</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line text-subtle">
              <tr>
                <td className="px-3.5 py-2.5 text-ink">Account name, email, role, password hash</td>
                <td className="px-3.5 py-2.5">Authentication and access control. Passwords use Argon2id and are never stored in plain text.</td>
              </tr>
              <tr>
                <td className="px-3.5 py-2.5 text-ink">Session metadata (IP address, browser user agent, timestamps)</td>
                <td className="px-3.5 py-2.5">Session security, revocation, and account audit history.</td>
              </tr>
              <tr>
                <td className="px-3.5 py-2.5 text-ink">Projects, models, datasets, tokenizers, jobs, checkpoints, metrics, experiments and evaluations</td>
                <td className="px-3.5 py-2.5">Providing the workspace you create inside Genesis.</td>
              </tr>
              <tr>
                <td className="px-3.5 py-2.5 text-ink">Worker and GPU Watcher data (environment names, reported hardware, GPU telemetry, heartbeats, events)</td>
                <td className="px-3.5 py-2.5">Showing real hardware status and scheduling authorized jobs.</td>
              </tr>
              <tr>
                <td className="px-3.5 py-2.5 text-ink">Google Drive connection data (Google email, OAuth tokens encrypted at rest, granted scope, import history)</td>
                <td className="px-3.5 py-2.5">Browsing, describing and importing files you explicitly choose from your Drive.</td>
              </tr>
              <tr>
                <td className="px-3.5 py-2.5 text-ink">Audit events, tutorial progress, application logs</td>
                <td className="px-3.5 py-2.5">Security review, troubleshooting, and learning progress. Logs do not contain passwords, raw session cookies, or raw OAuth tokens.</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="privacy-google-heading">
        <h2 id="privacy-google-heading" className="mt-8 text-[16px] font-semibold text-ink">
          2. Information from Google and Google Drive
        </h2>
        <p className="mt-2 text-[13px] leading-6 text-muted">
          Connecting Google Drive is optional and requires your explicit action and consent on
          Google's OAuth screen. Genesis requests only the read-only scope{' '}
          <code className="font-mono text-[11.5px] text-subtle">https://www.googleapis.com/auth/drive.readonly</code>
          . It reads the connected account's email address and display name from Google Drive's
          about endpoint with that same permission so it can show which account is connected. It
          does not request OpenID or email scopes, and does not request or use Google Drive write,
          upload, sharing, or deletion permissions.
        </p>
        <ul className="mt-3 list-disc space-y-1.5 pl-5 text-[12.5px] leading-5 text-subtle">
          <li>Google Drive is used only to list folders and files, read file metadata (name, type, size, modification time), and download files that you explicitly select for import or for a paired GPU runtime you control.</li>
          <li>Genesis never edits, uploads, shares, moves, or deletes your Drive files, and never changes Drive sharing permissions.</li>
          <li>Downloaded files are stored only in your Genesis account's storage and are not shared automatically with other Genesis users.</li>
          <li>Access and refresh tokens are encrypted at rest with a server-side key. Tokens are never displayed in the interface, logs, or exported account data.</li>
          <li>You can disconnect Google Drive at any time from Genesis. Disconnecting revokes the stored tokens with Google and removes them from the database.</li>
          <li>Genesis does not sell Google user data, does not use it for advertising, and does not use it to train generalized AI models. Files you import are processed only for the operation you request in your workspace.</li>
        </ul>
        <p className="mt-3 rounded-md border border-line bg-raised px-3.5 py-3 text-[12px] leading-5 text-subtle">
          Genesis's use and transfer to any other app of information received from Google APIs will
          adhere to the{' '}
          <a
            href="https://developers.google.com/terms/api-services-user-data-policy"
            target="_blank"
            rel="noreferrer"
            className="font-medium text-accent-bright hover:underline"
          >
            Google API Services User Data Policy
          </a>
          , including the Limited Use requirements.
        </p>
      </section>

      <section aria-labelledby="privacy-colab-heading">
        <h2 id="privacy-colab-heading" className="mt-8 text-[16px] font-semibold text-ink">
          3. Google Colab, Kaggle and external GPU runtimes
        </h2>
        <p className="mt-2 text-[13px] leading-6 text-muted">
          The GPU Watcher notebook runs inside a runtime you start yourself in your own Google
          Colab or Kaggle account. Genesis does not log in to Google, read your cookies, access your
          notebook files, or control your Colab session. The notebook downloads the current official
          agent script from the Genesis URL you enter and asks for a one-time pairing code created in
          Genesis. While the notebook cell runs, the agent sends only:
        </p>
        <ul className="mt-2 list-disc space-y-1.5 pl-5 text-[12.5px] leading-5 text-subtle">
          <li>Agent version, runtime status, and declared workload state (for example idle).</li>
          <li>GPU name, total/used memory, and GPU utilization reported by <code className="font-mono text-[11px]">nvidia-smi</code> in that runtime.</li>
        </ul>
        <p className="mt-2 text-[12.5px] leading-5 text-muted">
          If you explicitly select a dataset stored in your Genesis account, the agent downloads that
          single dataset version into the runtime folder you select, using its temporary agent token.
          No other datasets, files, credentials, or account data are sent. Because the Drive scope is
          read-only, Genesis cannot upload results back to your Drive; results stay in your runtime or
          your own storage unless you export them yourself. Google Colab and Kaggle operate under
          their own terms and privacy policies, and GPU cloud providers you connect operate under
          theirs.
        </p>
      </section>

      <section aria-labelledby="privacy-storage-heading">
        <h2 id="privacy-storage-heading" className="mt-8 text-[16px] font-semibold text-ink">
          4. How data is stored and protected
        </h2>
        <ul className="mt-2 list-disc space-y-1.5 pl-5 text-[12.5px] leading-5 text-subtle">
          <li>Data is stored on the server and storage volume operated by the Genesis deployment operator.</li>
          <li>Workspace data is scoped to your account. Other accounts cannot read your projects, datasets, files, workers, or Drive connection.</li>
          <li>Secrets such as raw passwords, raw session tokens, OAuth tokens, and agent tokens are hashed or encrypted at rest; temporary agent tokens are kept only in memory by the notebook.</li>
          <li>Transport is protected with HTTPS when the deployment uses a TLS domain. Session cookies are HttpOnly and state-changing requests require a per-session security token.</li>
          <li>Operators with server, database, or backup access can access all data stored on that deployment. Protect administrator access and hosting credentials accordingly.</li>
        </ul>
      </section>

      <section aria-labelledby="privacy-retention-heading">
        <h2 id="privacy-retention-heading" className="mt-8 text-[16px] font-semibold text-ink">
          5. Retention, deletion and your choices
        </h2>
        <ul className="mt-2 list-disc space-y-1.5 pl-5 text-[12.5px] leading-5 text-subtle">
          <li>Account and workspace data remains until you delete the resource, delete your account, or the deployment operator removes it.</li>
          <li>Delete your account from <strong className="text-subtle">Settings → Data and account</strong>. Deletion requires your password and explicit confirmation, signs out all sessions, and removes your account, projects, datasets, models, jobs, workers, compute environments, Drive connection and other owned resources. Unreferenced stored files are removed as well.</li>
          <li>Export a copy of your account data from <strong className="text-subtle">Settings → Data and account → Download data export</strong>. The export excludes password hashes, token secrets, and stored file bytes.</li>
          <li>Disconnect Google Drive from the Google Drive page. Genesis revokes the tokens with Google and deletes the stored connection. Files you already imported remain in your Genesis account until you delete them.</li>
          <li>Backups are controlled by the deployment operator and follow the operator's retention policy. Ask the operator to remove backups that contain your data if needed.</li>
          <li>Security and audit logs are retained according to the operator's log rotation and retention settings (see the confirmation notice above).</li>
        </ul>
      </section>

      <section aria-labelledby="privacy-external-heading">
        <h2 id="privacy-external-heading" className="mt-8 text-[16px] font-semibold text-ink">
          6. External services
        </h2>
        <ul className="mt-2 list-disc space-y-1.5 pl-5 text-[12.5px] leading-5 text-subtle">
          <li><strong className="text-subtle">Google</strong>: OAuth consent and Google Drive API (including Drive's about endpoint for the connected account email) when you connect Drive with read-only access. The notebook and agent script are downloaded from your Genesis server, then run in a Google Colab runtime that you start.</li>
          <li><strong className="text-subtle">GPU providers</strong>: RunPod, Vast.ai, Lambda, Paperspace, Lightning AI, Kaggle, Colab, or custom servers only receive the agent/worker traffic you explicitly start, under their own terms.</li>
          <li><strong className="text-subtle">Email provider</strong>: if the operator enables SMTP, the configured mail server receives the recipient address, subject, and verification or recovery link. Genesis does not send email when delivery is disabled.</li>
          <li><strong className="text-subtle">Hosting and network provider</strong>: processes normal connection metadata such as IP address and TLS traffic.</li>
        </ul>
      </section>

      <section aria-labelledby="privacy-contact-heading">
        <h2 id="privacy-contact-heading" className="mt-8 text-[16px] font-semibold text-ink">
          7. Contact
        </h2>
        <p className="mt-2 text-[13px] leading-6 text-muted">
          For privacy questions, access or deletion requests, or Google data questions, contact the
          operator of the Genesis deployment you use. If you use a managed Genesis instance, use the
          administrator contact provided by that workspace. The dedicated contact email address must
          be confirmed before these pages are published (see the notice above).
        </p>
      </section>

      <section aria-labelledby="privacy-changes-heading">
        <h2 id="privacy-changes-heading" className="mt-8 text-[16px] font-semibold text-ink">
          8. Changes to this policy
        </h2>
        <p className="mt-2 text-[13px] leading-6 text-muted">
          This policy may be updated when Genesis features or legal requirements change. The "Last
          updated" date shows the current version. Material changes affecting Google data handling
          will be reflected here before the change takes effect.
        </p>
      </section>
    </>
  );
}

function TermsContent() {
  return (
    <>
      <p className="eyebrow">Legal · Terms</p>
      <h1 className="mt-2 text-[28px] font-semibold leading-tight tracking-[-0.025em] text-ink">
        Terms of Service
      </h1>
      <p className="mt-2 text-[12px] text-faint">Last updated: 28 December 2026</p>
      <p className="mt-4 text-[13px] leading-6 text-muted">
        These terms govern access to and use of GCG Genesis ("Genesis", "the service"), an AI model
        development and training studio. By creating an account or using Genesis, you agree to these
        terms. If you use Genesis on behalf of an organization, you confirm that you are authorized
        to accept these terms for that organization.
      </p>

      <PendingNotice />

      <section aria-labelledby="terms-permitted-heading">
        <h2 id="terms-permitted-heading" className="mt-8 text-[16px] font-semibold text-ink">
          1. Permitted use
        </h2>
        <p className="mt-2 text-[13px] leading-6 text-muted">
          Genesis may be used to define models, manage datasets and tokenizers, run training,
          evaluations and checkpoints, and connect compute resources that you own or are authorized
          to use. You must comply with applicable laws, the terms of your hosting provider, Google's
          terms (when using Google Drive or Colab), and the terms of any GPU provider you connect.
        </p>
        <p className="mt-2 text-[13px] leading-6 text-muted">
          You may not use Genesis to violate law, infringe rights, distribute malware, probe or
          disrupt the service, bypass access controls, share your credentials, attempt to access
          another account's data, or circumvent Google Colab/Kaggle quotas, session limits,
          disconnection mechanisms, or any provider's usage rules. Automated abuse or excessive load
          may be rate limited or blocked.
        </p>
      </section>

      <section aria-labelledby="terms-accounts-heading">
        <h2 id="terms-accounts-heading" className="mt-8 text-[16px] font-semibold text-ink">
          2. Accounts and user responsibilities
        </h2>
        <ul className="mt-2 list-disc space-y-1.5 pl-5 text-[12.5px] leading-5 text-subtle">
          <li>Provide accurate account information and keep your password and session secure. You are responsible for activity under your account.</li>
          <li>You are responsible for the projects, datasets, models, prompts, files and jobs you create or import, and for having the right to use them.</li>
          <li>You are responsible for protecting the files you authorize Genesis to read from Google Drive and for the people with whom you share your workspace or deployed agents.</li>
          <li>Report suspected unauthorized access or security issues to the deployment operator promptly.</li>
        </ul>
      </section>

      <section aria-labelledby="terms-google-heading">
        <h2 id="terms-google-heading" className="mt-8 text-[16px] font-semibold text-ink">
          3. Google Drive and Google Colab
        </h2>
        <p className="mt-2 text-[13px] leading-6 text-muted">
          Google Drive access is optional, read-only, and controlled by the Google account owner
          through Google's consent screen. Genesis never receives write permission and cannot modify
          your Drive. You can revoke access from Genesis or from your Google account settings.
        </p>
        <p className="mt-2 text-[13px] leading-6 text-muted">
          The GPU Watcher notebook is user-initiated and runs only in a Google Colab, Kaggle or other
          runtime you control. Genesis does not automate Google login, start Colab runtimes, bypass
          GPU restrictions, or guarantee that a Colab session or GPU stays available. Availability is
          determined entirely by your provider's quotas, policies and your active session. Never
          treat a disconnected or expired session as an available GPU.
        </p>
      </section>

      <section aria-labelledby="terms-agents-heading">
        <h2 id="terms-agents-heading" className="mt-8 text-[16px] font-semibold text-ink">
          4. Agents, workers and external GPU resources
        </h2>
        <ul className="mt-2 list-disc space-y-1.5 pl-5 text-[12.5px] leading-5 text-subtle">
          <li>GPU Watcher agents are monitoring agents. They report hardware and runtime data and can download a dataset version you explicitly select; they do not accept remote commands or start training on Colab/Kaggle by themselves.</li>
          <li>Workers and Genesis Compute Agent execute owner-authorized isolated jobs on hardware you own or rent. Pairing codes and tokens are credentials: keep them private and revoke any environment or worker you no longer use.</li>
          <li>You are responsible for complying with the terms, acceptable-use policies, costs, and resource limits of every external GPU provider you connect.</li>
          <li>Third-party providers may change, throttle, suspend, or discontinue their services. Genesis is not responsible for provider outages, quota changes, or lost sessions.</li>
          <li>Do not use external compute to attack, scan, or abuse other systems, or to run workloads you are not authorized to run.</li>
        </ul>
      </section>

      <section aria-labelledby="terms-availability-heading">
        <h2 id="terms-availability-heading" className="mt-8 text-[16px] font-semibold text-ink">
          5. Availability and changes
        </h2>
        <p className="mt-2 text-[13px] leading-6 text-muted">
          Genesis is provided on an "as available" basis. This deployment does not offer a service
          level agreement, uptime guarantee, or data recoverability guarantee unless separately agreed
          in writing by the operator. Features, limits, integrations, and these terms may change.
          Maintenance, updates, security incidents, or third-party failures may interrupt the service.
          Keep your own copies of important data and verify backups with the operator.
        </p>
      </section>

      <section aria-labelledby="terms-suspension-heading">
        <h2 id="terms-suspension-heading" className="mt-8 text-[16px] font-semibold text-ink">
          6. Suspension and termination
        </h2>
        <p className="mt-2 text-[13px] leading-6 text-muted">
          The operator may suspend, restrict, or terminate an account or individual integration if
          these terms are violated, if there is a security risk, if required by law, or to protect the
          service and other users. You may stop using Genesis and delete your account at any time
          from Settings. Sections about responsibility, security, and data use survive termination
          where applicable.
        </p>
      </section>

      <section aria-labelledby="terms-liability-heading">
        <h2 id="terms-liability-heading" className="mt-8 text-[16px] font-semibold text-ink">
          7. Responsibility, security and limitations
        </h2>
        <p className="mt-2 text-[13px] leading-6 text-muted">
          Genesis is provided without warranties of any kind, express or implied, including
          merchantability, fitness for a particular purpose, and non-infringement, to the extent
          permitted by applicable law. The operator is not liable for indirect, incidental, special,
          or consequential damages, lost data, lost profits, training outcomes, model quality, or
          third-party provider costs, except where liability cannot be limited by law. The legal
          entity, jurisdiction, and any liability terms must be confirmed before publication (see the
          notice above).
        </p>
        <p className="mt-2 text-[13px] leading-6 text-muted">
          You are responsible for keeping your deployment secure: use HTTPS, protect the server and
          environment file, use strong passwords, restrict administrator access, and review logs and
          backups. No system is completely secure; test important workflows and keep independent
          copies of irreplaceable data.
        </p>
      </section>

      <section aria-labelledby="terms-compute-heading">
        <h2 id="terms-compute-heading" className="mt-8 text-[16px] font-semibold text-ink">
          8. Computational resources and costs
        </h2>
        <p className="mt-2 text-[13px] leading-6 text-muted">
          Training, evaluation, and remote jobs consume CPU, GPU, memory, storage, and network
          resources. You are responsible for the cost of hardware, cloud providers, Colab/Kaggle
          plans, and any other resources you connect. Genesis applies storage, upload, job and rate
          limits to protect the service; exceeding them may be rejected or throttled. Monitor your
          usage and stop jobs or agents you no longer need.
        </p>
      </section>

      <section aria-labelledby="terms-contact-heading">
        <h2 id="terms-contact-heading" className="mt-8 text-[16px] font-semibold text-ink">
          9. Contact and governing terms
        </h2>
        <p className="mt-2 text-[13px] leading-6 text-muted">
          Questions about these terms should be sent to the operator of this Genesis deployment using
          the administrator contact provided by the workspace. The governing law and competent courts
          must be confirmed by the operator before these pages are published (see the notice above).
        </p>
      </section>
    </>
  );
}

export function LegalPage({ kind }: { kind: LegalKind }) {
  const title = kind === 'privacy' ? 'Privacy Policy' : 'Terms of Service';
  return (
    <div className="min-h-screen bg-canvas">
      <header className="border-b border-line bg-[#0d1014]">
        <div className="mx-auto flex w-full max-w-[980px] items-center justify-between gap-4 px-5 py-4 sm:px-8">
          <Link
            to="/"
            className="rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-4 focus-visible:ring-offset-[#0d1014]"
            aria-label="GCG Genesis home"
          >
            <Logo />
          </Link>
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 rounded-md border border-line bg-raised px-3 py-1.5 text-[12px] font-medium text-ink transition-colors hover:border-line-strong hover:bg-overlay focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            <ArrowLeft size={13} aria-hidden="true" />
            Back to Genesis
          </Link>
        </div>
      </header>

      <main className="mx-auto w-full max-w-[980px] px-5 py-8 sm:px-8">
        <div className="mb-6 flex flex-wrap items-center gap-3 text-[12px]">
          <Link
            to="/privacy"
            className={`rounded-md border px-3 py-1.5 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
              kind === 'privacy'
                ? 'border-accent/50 bg-accent-soft text-ink'
                : 'border-line bg-raised text-muted hover:text-ink'
            }`}
            aria-current={kind === 'privacy' ? 'page' : undefined}
          >
            <span className="inline-flex items-center gap-1.5">
              <ShieldCheck size={13} aria-hidden="true" />
              Privacy Policy
            </span>
          </Link>
          <Link
            to="/terms"
            className={`rounded-md border px-3 py-1.5 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
              kind === 'terms'
                ? 'border-accent/50 bg-accent-soft text-ink'
                : 'border-line bg-raised text-muted hover:text-ink'
            }`}
            aria-current={kind === 'terms' ? 'page' : undefined}
          >
            <span className="inline-flex items-center gap-1.5">
              <FileText size={13} aria-hidden="true" />
              Terms of Service
            </span>
          </Link>
        </div>

        <article className="panel p-5 sm:p-8" aria-label={title}>
          {kind === 'privacy' ? <PrivacyContent /> : <TermsContent />}
          <LegalFooter kind={kind} />
        </article>

        <div className="mt-6 flex items-center gap-2 text-[11px] text-faint lg:hidden">
          <LogoMark className="h-4 w-4" />
          <span>GCG Genesis · {title}</span>
        </div>
      </main>
    </div>
  );
}
