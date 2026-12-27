import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  CircleHelp,
  ExternalLink,
  ListChecks,
  Search,
  SearchX,
  Wrench,
} from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Badge } from '@/components/ui/Badge';
import { EmptyState } from '@/components/ui/EmptyState';
import { PageHeader } from '@/components/ui/PageHeader';
import { cn } from '@/lib/cn';
import {
  HELP_ARTICLES,
  HELP_CATEGORIES,
  getHelpArticle,
  searchHelpArticles,
  type HelpArticle,
} from '@/lib/help';

function ArticleView({ article }: { article: HelpArticle }) {
  const category = HELP_CATEGORIES.find((item) => item.id === article.category);

  return (
    <article className="panel p-5 sm:p-7" aria-labelledby="help-article-title">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[10px] font-medium uppercase tracking-[0.12em] text-faint">
          {category?.label ?? article.category}
        </span>
        <Badge tone="outline">{article.steps.length} steps</Badge>
      </div>
      <h1
        id="help-article-title"
        className="mt-2 text-[22px] font-semibold leading-tight tracking-[-0.02em] text-ink"
      >
        {article.title}
      </h1>
      <p className="mt-2 max-w-[760px] text-[13px] leading-6 text-muted">{article.summary}</p>

      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <section className="rounded-md border border-line bg-canvas p-4">
          <h2 className="flex items-center gap-2 text-[12.5px] font-medium text-ink">
            <CircleHelp size={14} className="text-accent" aria-hidden="true" />
            What it is and why it exists
          </h2>
          <p className="mt-2 text-[12.5px] leading-5 text-muted">{article.what}</p>
          <p className="mt-2 text-[12.5px] leading-5 text-muted">{article.why}</p>
        </section>
        <section className="rounded-md border border-line bg-canvas p-4">
          <h2 className="flex items-center gap-2 text-[12.5px] font-medium text-ink">
            <CheckCircle2 size={14} className="text-success" aria-hidden="true" />
            When to use it and what you need first
          </h2>
          <p className="mt-2 text-[12.5px] leading-5 text-muted">{article.when}</p>
          {article.prerequisites.length > 0 ? (
            <ul className="mt-2 list-disc space-y-1 pl-4 text-[12px] leading-5 text-muted">
              {article.prerequisites.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-[12px] text-faint">No special prerequisites.</p>
          )}
        </section>
      </div>

      <section className="mt-6">
        <h2 className="flex items-center gap-2 text-[13px] font-medium text-ink">
          <BookOpen size={14} className="text-accent" aria-hidden="true" />
          How it works
        </h2>
        <div className="mt-2 space-y-2">
          {article.how.map((paragraph) => (
            <p key={paragraph} className="max-w-[860px] text-[12.5px] leading-6 text-muted">
              {paragraph}
            </p>
          ))}
        </div>
      </section>

      {article.options.length > 0 ? (
        <section className="mt-6">
          <h2 className="text-[13px] font-medium text-ink">Options and what each one means</h2>
          <dl className="mt-2 divide-y divide-line rounded-md border border-line">
            {article.options.map((option) => (
              <div key={option.name} className="grid gap-1 px-4 py-3 sm:grid-cols-[220px_minmax(0,1fr)] sm:gap-4">
                <dt className="font-mono text-[11.5px] font-medium text-subtle">{option.name}</dt>
                <dd className="text-[12.5px] leading-5 text-muted">{option.description}</dd>
              </div>
            ))}
          </dl>
        </section>
      ) : null}

      <section className="mt-6">
        <h2 className="flex items-center gap-2 text-[13px] font-medium text-ink">
          <ListChecks size={14} className="text-accent" aria-hidden="true" />
          Step by step
        </h2>
        <ol className="mt-2 space-y-2">
          {article.steps.map((step, index) => (
            <li key={`${index}-${step}`} className="flex items-start gap-3 text-[12.5px] leading-5 text-muted">
              <span className="mt-px flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-line bg-raised font-mono text-[10px] text-subtle">
                {index + 1}
              </span>
              {step}
            </li>
          ))}
        </ol>
      </section>

      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <section className="rounded-md border border-line bg-canvas p-4">
          <h2 className="text-[12.5px] font-medium text-ink">Practical example</h2>
          <p className="mt-2 text-[12.5px] leading-6 text-muted">{article.example}</p>
        </section>
        <section className="rounded-md border border-line bg-canvas p-4">
          <h2 className="text-[12.5px] font-medium text-ink">Expected result</h2>
          <p className="mt-2 text-[12.5px] leading-6 text-muted">{article.expected}</p>
        </section>
      </div>

      {article.errors.length > 0 ? (
        <section className="mt-6">
          <h2 className="flex items-center gap-2 text-[13px] font-medium text-ink">
            <AlertTriangle size={14} className="text-warning" aria-hidden="true" />
            Errors and how to solve them
          </h2>
          <div className="mt-2 space-y-2">
            {article.errors.map((item) => (
              <div
                key={item.problem}
                className="grid gap-1 rounded-md border border-line bg-canvas px-4 py-3 sm:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] sm:gap-4"
              >
                <p className="flex items-start gap-2 text-[12.5px] leading-5 text-danger-bright">
                  <Wrench size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
                  {item.problem}
                </p>
                <p className="text-[12.5px] leading-5 text-muted">{item.fix}</p>
              </div>
            ))}
          </div>
        </section>
      ) : null}

      {article.related.length > 0 ? (
        <section className="mt-6 border-t border-line pt-4">
          <h2 className="text-[13px] font-medium text-ink">Related functions</h2>
          <div className="mt-2 flex flex-wrap gap-2">
            {article.related.map((item) =>
              item.path ? (
                <Link
                  key={item.label}
                  to={item.path}
                  className="inline-flex items-center gap-1.5 rounded-md border border-line bg-raised px-3 py-1.5 text-[12px] text-subtle transition-colors hover:border-line-strong hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                >
                  {item.label}
                  <ExternalLink size={12} aria-hidden="true" />
                </Link>
              ) : (
                <Link
                  key={item.label}
                  to={`/help?article=${encodeURIComponent(item.article ?? '')}`}
                  className="inline-flex items-center gap-1.5 rounded-md border border-line bg-raised px-3 py-1.5 text-[12px] text-subtle transition-colors hover:border-line-strong hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                >
                  {item.label}
                  <ArrowRight size={12} aria-hidden="true" />
                </Link>
              ),
            )}
          </div>
        </section>
      ) : null}
    </article>
  );
}

export function HelpCenterPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedId = searchParams.get('article');
  const [query, setQuery] = useState('');
  const selected = getHelpArticle(selectedId) ?? HELP_ARTICLES[0];

  const filtered = useMemo(() => searchHelpArticles(query), [query]);
  const grouped = useMemo(() => {
    return HELP_CATEGORIES.map((category) => ({
      category,
      articles: filtered.filter((article) => article.category === category.id),
    })).filter((group) => group.articles.length > 0);
  }, [filtered]);

  const selectArticle = (id: string) => {
    setSearchParams({ article: id });
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Help Center"
        title="Documentation and tutorials"
        description="Every Genesis function has a guide: what it is, why it exists, prerequisites, options, steps, an example, expected results, and error fixes. Content matches this v0.9.1 build."
      />

      <div className="grid gap-5 lg:grid-cols-[300px_minmax(0,1fr)]">
        <aside className="panel h-fit overflow-hidden lg:sticky lg:top-20" aria-label="Help navigation">
          <div className="border-b border-line p-3">
            <div className="relative">
              <Search
                size={15}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-faint"
                aria-hidden="true"
              />
              <input
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search guides, options, errors…"
                aria-label="Search documentation"
                className="control h-9 pl-9"
              />
            </div>
          </div>

          <nav className="max-h-[65vh] overflow-y-auto p-2">
            {query.trim() && filtered.length === 0 ? (
              <EmptyState
                icon={SearchX}
                title="No guides match"
                description="Try a shorter term, an error code, or a parameter name."
              />
            ) : (
              grouped.map(({ category, articles }) => (
                <div key={category.id} className="mb-4">
                  <p className="px-2 py-1.5 font-mono text-[10px] font-medium uppercase tracking-[0.12em] text-faint">
                    {category.label}
                  </p>
                  <div className="space-y-0.5">
                    {articles.map((article) => (
                      <button
                        key={article.id}
                        type="button"
                        onClick={() => selectArticle(article.id)}
                        aria-current={article.id === selected.id ? 'page' : undefined}
                        className={cn(
                          'w-full rounded-md px-2.5 py-2 text-left text-[12.5px] leading-5 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                          article.id === selected.id
                            ? 'bg-raised text-ink shadow-[inset_2px_0_0_0_#8492f7]'
                            : 'text-muted hover:bg-raised/60 hover:text-subtle',
                        )}
                      >
                        {article.title}
                      </button>
                    ))}
                  </div>
                </div>
              ))
            )}
          </nav>
        </aside>

        <div className="min-w-0 space-y-4">
          <Alert variant="info">
            <p className="text-[12px] leading-5">
              Use the search to find a parameter or error code. In Training Center, information
              icons next to parameters open short explanations from this documentation.
            </p>
          </Alert>
          <ArticleView article={selected} />
        </div>
      </div>
    </div>
  );
}
