import type { AgentRunResponse } from '@omnexa/contracts';

interface DelegationTreeProps {
  runs: AgentRunResponse[];
}

interface RunNode {
  run: AgentRunResponse;
  children: RunNode[];
  /** True when this node's parent link formed a cycle and was cut. */
  cycleCut?: boolean;
}

/**
 * Build the delegation forest. Orphans (parent not in the list) are
 * roots. Cycles in parent_run_id (corrupt data) must not drop runs
 * or recurse forever: the link that would close a cycle is cut, the
 * node becomes a root, and it is labelled as a cycle.
 */
export function buildRunTree(runs: AgentRunResponse[]): RunNode[] {
  const nodes = new Map<string, RunNode>(runs.map((run) => [run.id, { run, children: [] }]));
  const roots: RunNode[] = [];

  const reaches = (from: RunNode, targetId: string, seen: Set<string>): boolean => {
    if (from.run.id === targetId) return true;
    if (seen.has(from.run.id)) return false;
    seen.add(from.run.id);
    return from.children.some((child) => reaches(child, targetId, seen));
  };

  for (const node of nodes.values()) {
    const parentId = node.run.parent_run_id;
    const parent = parentId ? nodes.get(parentId) : undefined;
    if (!parent || parent === node) {
      if (parent === node) node.cycleCut = true;
      roots.push(node);
      continue;
    }
    // Adding node under parent closes a cycle if parent is already
    // in node's subtree (including through links added earlier).
    if (reaches(node, parent.run.id, new Set())) {
      node.cycleCut = true;
      roots.push(node);
      continue;
    }
    parent.children.push(node);
  }
  return roots;
}

function statusClasses(status: string): string {
  switch (status) {
    case 'completed':
      return 'bg-green-100 text-green-800 dark:bg-green-900/30 dark:text-green-400';
    case 'failed':
      return 'bg-red-100 text-red-800 dark:bg-red-900/30 dark:text-red-400';
    case 'running':
      return 'bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-400';
    case 'cancelled':
      return 'bg-slate-100 text-slate-800 dark:bg-slate-700 dark:text-slate-300';
    default:
      return 'bg-yellow-100 text-yellow-800 dark:bg-yellow-900/30 dark:text-yellow-400';
  }
}

function RunBranch({ node, seen }: { node: RunNode; seen: Set<string> }) {
  const { run, children } = node;
  // Belt and braces: never render the same run twice in one path.
  if (seen.has(run.id)) return null;
  const nextSeen = new Set(seen).add(run.id);
  return (
    <li className="py-1">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-xs text-slate-600 dark:text-slate-400">
          {run.id.slice(0, 8)}…
        </span>
        <span className="text-sm text-slate-900 dark:text-slate-100">
          {run.goal ?? 'Agent run'}
        </span>
        <span
          className={`px-2 py-0.5 rounded-full text-xs font-medium ${statusClasses(run.status)}`}
        >
          {run.status}
        </span>
        <span className="text-xs text-slate-600 dark:text-slate-400">
          depth {run.depth ?? 0} · {run.tokens_used} tokens · {run.tool_calls_made} tool calls
        </span>
        {node.cycleCut && (
          <span className="text-xs font-medium text-amber-700 dark:text-amber-400">
            (parent cycle detected; shown as root)
          </span>
        )}
      </div>
      {run.error && <p className="mt-1 text-xs text-red-700 dark:text-red-400">{run.error}</p>}
      {children.length > 0 && (
        <ul className="ml-4 mt-1 border-l border-slate-200 pl-4 dark:border-slate-700">
          {children.map((child) => (
            <RunBranch key={child.run.id} node={child} seen={nextSeen} />
          ))}
        </ul>
      )}
    </li>
  );
}

export function DelegationTree({ runs }: DelegationTreeProps) {
  if (runs.length === 0) {
    return <p className="text-sm text-slate-600 dark:text-slate-400">No agent runs to display.</p>;
  }
  return (
    <ul aria-label="Agent delegation tree">
      {buildRunTree(runs).map((node) => (
        <RunBranch key={node.run.id} node={node} seen={new Set()} />
      ))}
    </ul>
  );
}
