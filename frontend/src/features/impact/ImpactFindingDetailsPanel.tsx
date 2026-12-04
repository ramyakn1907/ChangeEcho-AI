import React, { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, FileSearch, GitCommitHorizontal } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { EmptyState, ErrorState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import { impactService } from '../../services/impact-service';
import type { ImpactEvidence, ImpactFinding, ImpactPath } from '../../types/models';

export interface ImpactFindingDetailsPanelProps {
  analysisId: number;
  findingId: number | null;
  fallbackFinding?: ImpactFinding | null;
}

const SEVERITY_BADGE_VARIANT: Record<string, BadgeVariant> = {
  critical: 'error',
  high: 'error',
  medium: 'warning',
  low: 'info',
  informational: 'neutral',
};

export const ImpactFindingDetailsPanel: React.FC<ImpactFindingDetailsPanelProps> = ({
  analysisId,
  findingId,
  fallbackFinding = null,
}) => {
  const [finding, setFinding] = useState<ImpactFinding | null>(fallbackFinding);
  const [evidence, setEvidence] = useState<ImpactEvidence[]>([]);
  const [path, setPath] = useState<ImpactPath | null>(fallbackFinding?.impact_path ?? null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDetails = useCallback(async () => {
    if (!findingId) return;
    setLoading(true);
    setError(null);
    try {
      const [detailData, evidenceData, pathData] = await Promise.all([
        impactService.getFinding(analysisId, findingId),
        impactService.getFindingEvidence(analysisId, findingId),
        impactService.getFindingPath(analysisId, findingId),
      ]);
      setFinding(detailData);
      setEvidence(evidenceData);
      setPath(pathData);
    } catch (err) {
      setFinding(fallbackFinding);
      setPath(fallbackFinding?.impact_path ?? null);
      setError(err instanceof Error ? err.message : 'Unable to load finding details.');
    } finally {
      setLoading(false);
    }
  }, [analysisId, findingId, fallbackFinding]);

  useEffect(() => {
    if (findingId) {
      void loadDetails();
    } else {
      setFinding(null);
      setEvidence([]);
      setPath(null);
      setError(null);
    }
  }, [findingId, loadDetails]);

  if (!findingId) {
    return (
      <Card>
        <EmptyState
          title="Select an impact finding"
          description="Choose a finding from the list to inspect its dependency path, traceable evidence records, and confidence classification."
        />
      </Card>
    );
  }

  const needsReview = finding ? finding.confidence < 60 || finding.impact_type === 'unresolved' : false;

  return (
    <Card className="space-y-4">
      <div className="flex items-start justify-between gap-3 border-b border-slate-800 pb-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <FileSearch className="h-4 w-4 shrink-0 text-indigo-300" />
            <h3 className="truncate text-sm font-semibold text-white">
              Finding #{findingId} · {finding?.affected_component ?? 'Loading...'}
            </h3>
          </div>
          {finding?.affected_file_path && (
            <p className="mt-0.5 truncate font-mono text-xs text-slate-400">
              {finding.affected_file_path}
              {finding.affected_symbol ? ` · ${finding.affected_symbol}` : ''}
            </p>
          )}
        </div>
        {finding && (
          <Badge
            label={finding.severity}
            variant={SEVERITY_BADGE_VARIANT[finding.severity.toLowerCase()] ?? 'neutral'}
          />
        )}
      </div>

      {loading ? (
        <SkeletonLoader lines={5} />
      ) : (
        <>
          {error && <ErrorState message={error} onRetry={() => void loadDetails()} />}

          {finding && (
            <>
              <dl className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
                <div>
                  <dt className="uppercase text-slate-400">Impact Score</dt>
                  <dd className="mt-1 font-mono text-sm font-semibold text-white">
                    {finding.impact_score.toFixed(1)}
                  </dd>
                </div>
                <div>
                  <dt className="uppercase text-slate-400">Distance</dt>
                  <dd className="mt-1 font-mono text-slate-200">{finding.dependency_distance}</dd>
                </div>
                <div>
                  <dt className="uppercase text-slate-400">Evidence Confidence</dt>
                  <dd className="mt-1 font-mono text-slate-200">
                    {finding.confidence.toFixed(0)}%
                  </dd>
                </div>
                <div>
                  <dt className="uppercase text-slate-400">Impact Type</dt>
                  <dd className="mt-1 text-slate-200">{finding.impact_type}</dd>
                </div>
              </dl>

              <p className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-200">
                {finding.explanation}
              </p>

              {needsReview && (
                <div className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                  <span>
                    Human review recommended: confidence is below 60% or the dependency relationship
                    is marked unresolved.
                  </span>
                </div>
              )}
            </>
          )}

          <div className="space-y-2 border-t border-slate-800 pt-3">
            <div className="flex items-center gap-1.5 text-xs font-medium text-slate-200">
              <GitCommitHorizontal className="h-3.5 w-3.5 text-sky-400" />
              <span>Dependency Path</span>
            </div>
            {path && path.path_nodes.length > 0 ? (
              <div className="space-y-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs">
                <div className="flex flex-wrap items-center gap-1.5 font-mono text-slate-200">
                  {path.path_nodes.map((node, idx) => (
                    <React.Fragment key={`${node}-${idx}`}>
                      <span className="rounded bg-slate-800 px-2 py-0.5">{node}</span>
                      {idx < path.path_nodes.length - 1 && (
                        <span className="text-sky-400">
                          —[{path.relationship_types[idx] ?? 'depends_on'}]→
                        </span>
                      )}
                    </React.Fragment>
                  ))}
                </div>
                {path.source_file_paths.length > 0 && (
                  <p className="font-mono text-[11px] text-slate-400">
                    Files: {path.source_file_paths.join(', ')}
                  </p>
                )}
              </div>
            ) : (
              <p className="text-xs text-slate-500">No dependency path recorded.</p>
            )}
          </div>

          <div className="space-y-2 border-t border-slate-800 pt-3">
            <p className="text-xs font-medium text-slate-200">
              Confirmed Traceable Evidence ({evidence.length})
            </p>
            {evidence.length === 0 ? (
              <p className="text-xs text-slate-500">
                No persisted evidence records returned for this finding.
              </p>
            ) : (
              <ul className="space-y-2">
                {evidence.map((ev, idx) => (
                  <li
                    key={ev.id ?? `${ev.source_reference}-${idx}`}
                    className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <Badge label={ev.source_type} variant="info" />
                      <span className="font-mono text-[11px] text-slate-400">
                        Confidence: {ev.confidence.toFixed(0)}%
                      </span>
                    </div>
                    <p className="mt-1.5 font-mono text-[11px] text-indigo-300">
                      {ev.source_reference}
                    </p>
                    <p className="mt-1 text-slate-200">{ev.content}</p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </>
      )}
    </Card>
  );
};
