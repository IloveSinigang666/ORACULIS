/** Placeholder page for modules scheduled in later phases. */

export function Placeholder({ title, phase }: { title: string; phase: string }) {
  return (
    <div className="flex h-full items-center justify-center">
      <div className="text-center">
        <div className="text-lg font-semibold text-slate-300">{title}</div>
        <p className="mt-2 max-w-md text-sm text-slate-500">
          This module is scheduled for Phase {phase}. See{' '}
          <code className="rounded bg-slate-800 px-1 text-slate-400">docs/roadmap.md</code> and the
          feature tracker in{' '}
          <code className="rounded bg-slate-800 px-1 text-slate-400">docs/FEATURES.md</code>.
        </p>
      </div>
    </div>
  )
}
