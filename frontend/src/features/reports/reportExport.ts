import type { ConsolidatedAnalysisReport } from '../../types/models';

export function escapeHtml(value: unknown): string {
  const str = value == null ? '' : String(value);
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function exportReportAsJson(report: ConsolidatedAnalysisReport): void {
  const payload = JSON.stringify(report, null, 2);
  const blob = new Blob([payload], { type: 'application/json;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = `changeecho-analysis-${report.analysisId}-report.json`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

export function buildSafePrintableHtml(report: ConsolidatedAnalysisReport): string {
  const repoName = escapeHtml(
    report.repository?.name ?? `Repository #${report.diffAnalysis?.repository_id ?? 'Unknown'}`,
  );
  const status = escapeHtml(
    report.pipelineStatus?.status ?? report.diffAnalysis?.status ?? 'unknown',
  );
  const diffStats = report.diffAnalysis?.statistics ?? report.completeAnalysis?.change_statistics;
  const riskLevel = escapeHtml(
    report.riskAssessment?.output.release_readiness.overall_risk_level ?? 'Unavailable',
  );
  const impactCount = report.impactAnalysis?.total_findings ?? 0;

  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>ChangeEcho AI Report - Analysis #${escapeHtml(report.analysisId)}</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; color: #0f172a; margin: 32px; line-height: 1.5; }
    h1, h2 { color: #0f172a; }
    .meta { color: #475569; font-size: 13px; margin-bottom: 24px; }
    .grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 24px; }
    .card { border: 1px solid #cbd5e1; border-radius: 8px; padding: 12px; }
    .label { font-size: 11px; text-transform: uppercase; color: #64748b; }
    .val { font-size: 18px; font-weight: 600; margin-top: 4px; }
  </style>
</head>
<body>
  <h1>ChangeEcho AI — Analysis Report #${escapeHtml(report.analysisId)}</h1>
  <div class="meta">
    Repository: <strong>${repoName}</strong> · Status: <strong>${status}</strong> · Overall Risk: <strong>${riskLevel}</strong>
  </div>
  <div class="grid">
    <div class="card"><div class="label">Files Changed</div><div class="val">${escapeHtml(diffStats?.total_files ?? 'Unavailable')}</div></div>
    <div class="card"><div class="label">Changed Symbols</div><div class="val">${escapeHtml(diffStats?.total_symbol_changes ?? 'Unavailable')}</div></div>
    <div class="card"><div class="label">Impact Findings</div><div class="val">${escapeHtml(impactCount)}</div></div>
  </div>
  <p><em>Note: Impact and risk scores are heuristic assessments, not measured failure probabilities.</em></p>
</body>
</html>`;
}
