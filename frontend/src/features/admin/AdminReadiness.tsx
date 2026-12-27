import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleDashed,
  Copy,
  KeyRound,
  RefreshCw,
  ShieldCheck,
  Terminal,
  Wrench,
  XCircle,
} from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { PageHeader } from '@/components/ui/PageHeader';
import {
  AdminApiError,
  adminApi,
  type ReadinessCheck,
  type ReadinessResponse,
  type ReadinessStatus,
  type SetupGuide,
} from '@/lib/adminApi';

export type BadgeTone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'outline';

export const READINESS_META: Record<
  ReadinessStatus,
  { label: string; tone: BadgeTone; Icon: typeof CheckCircle2 }
> = {
  ok: { label: 'Correcto', tone: 'success', Icon: CheckCircle2 },
  warning: { label: 'Advertencia', tone: 'warning', Icon: AlertTriangle },
  error: { label: 'Error', tone: 'danger', Icon: XCircle },
  not_configured: { label: 'Pendiente de configurar', tone: 'outline', Icon: CircleDashed },
  manual: { label: 'Requiere intervención manual', tone: 'accent', Icon: Wrench },
  unverifiable: { label: 'No verificable desde Genesis', tone: 'neutral', Icon: CircleDashed },
};

export function ReadinessBadge({ status }: { status: ReadinessStatus }) {
  const meta = READINESS_META[status];
  return (
    <Badge tone={meta.tone} dot>
      {meta.label}
    </Badge>
  );
}

export function CommandBlock({ commands, compact = false }: { commands: string[]; compact?: boolean }) {
  const [copied, setCopied] = useState<number | null>(null);
  const copy = async (index: number) => {
    try {
      await navigator.clipboard.writeText(commands[index]);
      setCopied(index);
      window.setTimeout(() => setCopied(null), 1600);
    } catch {
      setCopied(null);
    }
  };
  if (!commands.length) {
    return null;
  }
  return (
    <div className={compact ? 'space-y-1.5' : 'space-y-2'}>
      {commands.map((command, index) => (
        <div
          key={`${index}-${command.slice(0, 24)}`}
          className="group flex items-start gap-2 rounded-md border border-line bg-canvas px-2.5 py-2"
        >
          <pre className="min-w-0 flex-1 overflow-x-auto whitespace-pre-wrap break-all font-mono text-[11.5px] leading-5 text-subtle">
            {command}
          </pre>
          <button
            type="button"
            onClick={() => void copy(index)}
            aria-label="Copiar comando"
            title="Copiar comando"
            className="mt-0.5 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded text-faint transition-colors hover:bg-raised hover:text-ink"
          >
            {copied === index ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
          </button>
        </div>
      ))}
    </div>
  );
}

function CheckCard({ check }: { check: ReadinessCheck }) {
  const [open, setOpen] = useState(check.status !== 'ok');
  const meta = READINESS_META[check.status];
  const Icon = meta.Icon;
  const hasDetails =
    check.missing || check.how_to_fix || check.commands.length > 0 || check.details || check.meaning;
  return (
    <div className="rounded-lg border border-line bg-surface">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="flex w-full items-start gap-3 px-3.5 py-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
      >
        <Icon
          size={16}
          className={`mt-0.5 shrink-0 ${
            check.status === 'ok'
              ? 'text-success'
              : check.status === 'error'
                ? 'text-danger'
                : check.status === 'warning'
                  ? 'text-warning'
                  : 'text-faint'
          }`}
          aria-hidden="true"
        />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[13px] font-medium text-ink">{check.name}</span>
            <ReadinessBadge status={check.status} />
            {check.requires_ssh ? <Badge tone="neutral">SSH</Badge> : null}
            {check.requires_manual ? <Badge tone="neutral">Manual</Badge> : null}
            {check.requires_credentials ? <Badge tone="neutral">Credenciales externas</Badge> : null}
            {check.auto_fixable ? <Badge tone="accent">Automático</Badge> : null}
          </div>
          <p className="mt-1 text-[12px] leading-5 text-muted">{check.missing || check.meaning}</p>
        </div>
        {hasDetails ? (
          open ? (
            <ChevronDown size={15} className="mt-1 shrink-0 text-faint" aria-hidden="true" />
          ) : (
            <ChevronRight size={15} className="mt-1 shrink-0 text-faint" aria-hidden="true" />
          )
        ) : null}
      </button>
      {open && hasDetails ? (
        <div className="space-y-3 border-t border-line px-3.5 py-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <p className="eyebrow">Qué significa</p>
              <p className="mt-1 text-[12px] leading-5 text-subtle">{check.meaning}</p>
            </div>
            <div>
              <p className="eyebrow">Por qué importa</p>
              <p className="mt-1 text-[12px] leading-5 text-subtle">{check.why_it_matters}</p>
            </div>
          </div>
          {check.details ? (
            <div>
              <p className="eyebrow">Detalle observado</p>
              <p className="mt-1 text-[12px] leading-5 text-muted">{check.details}</p>
            </div>
          ) : null}
          {check.missing ? (
            <div>
              <p className="eyebrow">Qué falta</p>
              <p className="mt-1 text-[12px] leading-5 text-subtle">{check.missing}</p>
            </div>
          ) : null}
          {check.how_to_fix ? (
            <div>
              <p className="eyebrow">Cómo solucionarlo</p>
              <p className="mt-1 whitespace-pre-wrap text-[12px] leading-5 text-subtle">{check.how_to_fix}</p>
            </div>
          ) : null}
          {check.commands.length ? (
            <div>
              <p className="eyebrow flex items-center gap-1.5">
                <Terminal size={11} aria-hidden="true" /> Comandos exactos
              </p>
              <div className="mt-1.5">
                <CommandBlock commands={check.commands} compact />
              </div>
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function GuidePanel({ guide }: { guide: SetupGuide }) {
  return (
    <div className="panel p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="text-[15px] font-semibold text-ink">{guide.title}</h3>
          <p className="mt-1 text-[12.5px] leading-5 text-muted">{guide.summary}</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <ReadinessBadge status={guide.status} />
          {guide.requires_ssh ? <Badge tone="neutral">SSH</Badge> : null}
          {guide.requires_credentials ? <Badge tone="neutral">Credenciales</Badge> : null}
        </div>
      </div>

      <ol className="mt-4 space-y-3">
        {guide.steps.map((step, index) => (
          <li key={step.title} className="rounded-md border border-line bg-canvas/60 px-3.5 py-3">
            <div className="flex items-start gap-2.5">
              <span className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-accent-soft font-mono text-[10.5px] font-semibold text-accent-bright">
                {index + 1}
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-[13px] font-medium text-ink">{step.title}</p>
                <p className="mt-1 text-[12px] leading-5 text-muted">{step.detail}</p>
                {step.technical ? (
                  <pre className="mt-2 overflow-x-auto whitespace-pre-wrap break-words rounded border border-line bg-surface px-2.5 py-2 font-mono text-[11px] leading-5 text-subtle">
                    {step.technical}
                  </pre>
                ) : null}
                {step.commands.length ? (
                  <div className="mt-2">
                    <CommandBlock commands={step.commands} compact />
                  </div>
                ) : null}
              </div>
            </div>
          </li>
        ))}
      </ol>

      {guide.env_vars.length ? (
        <div className="mt-4">
          <p className="eyebrow">Variables de entorno necesarias (sin valores)</p>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {guide.env_vars.map((name) => (
              <code key={name} className="rounded border border-line bg-canvas px-1.5 py-0.5 font-mono text-[11px] text-subtle">
                {name}
              </code>
            ))}
          </div>
        </div>
      ) : null}
      {guide.verify ? (
        <p className="mt-3 flex items-start gap-1.5 text-[12px] leading-5 text-muted">
          <ShieldCheck size={13} className="mt-0.5 shrink-0 text-success" aria-hidden="true" />
          <span>
            <span className="font-medium text-subtle">Cómo comprobar que funcionó:</span> {guide.verify}
          </span>
        </p>
      ) : null}
    </div>
  );
}

const CATEGORY_LABELS: Record<string, string> = {
  domain: 'Dominio',
  transport: 'HTTPS y transporte',
  security: 'Seguridad',
  database: 'Base de datos',
  services: 'Servicios',
  compute: 'Workers y agentes',
  integrations: 'Integraciones',
  backups: 'Backups',
  storage: 'Almacenamiento',
  permissions: 'Permisos',
  config: 'Configuración',
  integrity: 'Integridad',
};

export function AdminReadinessSection() {
  const [data, setData] = useState<ReadinessResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [guideKey, setGuideKey] = useState<string>('admin_console');

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await adminApi.readiness();
      setData(response);
      if (response.guides.length && !response.guides.some((guide) => guide.key === guideKey)) {
        setGuideKey(response.guides[0].key);
      }
    } catch (caught) {
      setError(caught instanceof AdminApiError ? caught.message : 'No se pudo cargar Production Readiness.');
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const grouped = useMemo(() => {
    const groups = new Map<string, ReadinessCheck[]>();
    for (const check of data?.checks ?? []) {
      const list = groups.get(check.category) ?? [];
      list.push(check);
      groups.set(check.category, list);
    }
    return Array.from(groups.entries());
  }, [data]);

  const selectedGuide = data?.guides.find((guide) => guide.key === guideKey) ?? data?.guides[0];

  return (
    <div className="space-y-5">
      <PageHeader
        eyebrow="Production Readiness"
        title="Production Readiness"
        description="Estado real de Genesis para funcionar en producción, qué falta y cómo solucionarlo. Cada comprobación se ejecuta contra la configuración y el servidor actuales; lo que no se puede verificar desde aquí se indica como tal."
        actions={
          <Button variant="secondary" onClick={() => void load()} loading={loading}>
            <RefreshCw size={14} aria-hidden="true" />
            Volver a comprobar
          </Button>
        }
      />

      {error ? <Alert variant="error">{error}</Alert> : null}

      {data ? (
        <>
          <div className="panel p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <ReadinessBadge status={data.overall} />
                <span className="text-[12.5px] text-muted">
                  Versión {data.version} · Generado {new Date(data.generated_at).toLocaleString()}
                </span>
              </div>
              <div className="flex flex-wrap gap-2 text-[11.5px]">
                <Badge tone="success">{data.summary.ok} correctos</Badge>
                <Badge tone="warning">{data.summary.warning} advertencias</Badge>
                <Badge tone="danger">{data.summary.error} errores</Badge>
                <Badge tone="outline">{data.summary.not_configured} por configurar</Badge>
                <Badge tone="accent">{data.summary.manual} manuales</Badge>
                <Badge tone="neutral">{data.summary.unverifiable} no verificables</Badge>
              </div>
            </div>
            {data.overall === 'ok' ? (
              <Alert variant="success" className="mt-3">
                Todas las comprobaciones ejecutadas desde Genesis están correctas. Las comprobaciones marcadas como no
                verificables requieren acceso al servidor o a servicios externos.
              </Alert>
            ) : null}
          </div>

          <section className="space-y-4">
            <h2 className="text-[15px] font-semibold text-ink">Comprobaciones</h2>
            {grouped.map(([category, checks]) => (
              <div key={category} className="space-y-2">
                <p className="eyebrow">{CATEGORY_LABELS[category] ?? category}</p>
                <div className="space-y-2">
                  {checks.map((check) => (
                    <CheckCard key={check.key} check={check} />
                  ))}
                </div>
              </div>
            ))}
          </section>

          <section className="space-y-3">
            <div>
              <h2 className="text-[15px] font-semibold text-ink">Asistente de configuración</h2>
              <p className="mt-1 text-[12.5px] leading-5 text-muted">
                Guías paso a paso. Las tareas que necesitan SSH o credenciales externas se detienen y te indican exactamente
                qué hacer, dónde y cómo comprobarlo. Genesis no inventa credenciales ni simula pasos completados.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {data.guides.map((guide) => (
                <button
                  key={guide.key}
                  type="button"
                  onClick={() => setGuideKey(guide.key)}
                  className={`inline-flex items-center gap-2 rounded-md border px-3 py-1.5 text-[12px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
                    selectedGuide?.key === guide.key
                      ? 'border-accent/40 bg-accent-soft text-accent-bright'
                      : 'border-line bg-surface text-muted hover:text-ink'
                  }`}
                >
                  {guide.key === 'admin_console' ? <KeyRound size={13} aria-hidden="true" /> : null}
                  {guide.title}
                </button>
              ))}
            </div>
            {selectedGuide ? <GuidePanel guide={selectedGuide} /> : null}
          </section>
        </>
      ) : loading ? (
        <div className="panel p-6 text-[12.5px] text-muted" role="status">
          Ejecutando comprobaciones de Production Readiness…
        </div>
      ) : null}
    </div>
  );
}
