import { Link } from 'react-router-dom';
import { BookOpen } from 'lucide-react';

import { getTutorialLesson, type TutorialLesson } from '@/lib/tutorial';

/** Compact contextual links from a module to related tutorial lessons. */
export function ContextHelp({
  lessonIds,
  label = 'Tutorial',
}: {
  lessonIds: string[];
  label?: string;
}) {
  const lessons = lessonIds
    .map((lessonId) => getTutorialLesson(lessonId))
    .filter((lesson): lesson is TutorialLesson => Boolean(lesson));

  if (lessons.length === 0) {
    return null;
  }

  return (
    <div className="-mt-2 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[11.5px] leading-5 text-faint">
      <span className="inline-flex items-center gap-1.5 font-mono text-[10px] font-medium uppercase tracking-[0.1em]">
        <BookOpen size={13} aria-hidden="true" />
        {label}
      </span>
      {lessons.map((lesson) => (
        <Link
          key={lesson.id}
          to={`/tutorial/${lesson.id}`}
          className="rounded text-muted underline decoration-[#333b49] underline-offset-2 transition-colors hover:text-accent-bright focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          {lesson.title}
        </Link>
      ))}
    </div>
  );
}
