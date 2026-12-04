import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, RefreshCw, ShieldAlert } from 'lucide-react';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { PageHeader } from '../../components/common/PageHeader';
import {
  ConfirmationDialog,
  ErrorState,
  SkeletonLoader,
} from '../../components/feedback/FeedbackStates';
import { ToastNotification, type ToastMessage } from '../../components/feedback/ToastNotification';
import { testCaseGenerationService } from '../../services/test-case-generation-service';
import { testCodeGenerationService } from '../../services/test-code-generation-service';
import { testDiscoveryService } from '../../services/test-discovery-service';
import { testPrioritizationService } from '../../services/test-prioritization-service';
import { testStrategyService } from '../../services/test-strategy-service';
import type {
  CoverageGap,
  DiscoveredTest,
  GeneratedTestCase,
  PrioritizedTest,
  PrioritizeTestsRequest,
  RegressionPlan,
  TestCodeArtifact,
  TestDiscoverySummary,
  TestSourceMapping,
  TestStrategy,
} from '../../types/models';
import { CoverageGapPanel } from './CoverageGapPanel';
import { RegressionPlanPanel } from './RegressionPlanPanel';
import { TestCaseDetailsPanel } from './TestCaseDetailsPanel';
import { TestCaseGenerationPanel } from './TestCaseGenerationPanel';
import { TestCodeGenerationPanel } from './TestCodeGenerationPanel';
import { TestDiscoveryPanel } from './TestDiscoveryPanel';
import { TestIntelligenceSummary } from './TestIntelligenceSummary';
import { TestPrioritizationPanel } from './TestPrioritizationPanel';
import { TestSourceMappingPanel } from './TestSourceMappingPanel';
import { TestStrategyPanel } from './TestStrategyPanel';

type TestTab =
  | 'strategy'
  | 'discovery'
  | 'gaps'
  | 'prioritization'
  | 'regression'
  | 'generated_cases'
  | 'generated_code';

export const TestDiscoveryPage: React.FC = () => {
  const { analysisId } = useParams();
  const id = Number(analysisId);

  const [activeTab, setActiveTab] = useState<TestTab>('strategy');
  const [strategy, setStrategy] = useState<TestStrategy | null>(null);
  const [discoveredTests, setDiscoveredTests] = useState<DiscoveredTest[]>([]);
  const [mappings, setMappings] = useState<TestSourceMapping[]>([]);
  const [coverageGaps, setCoverageGaps] = useState<CoverageGap[] | null>(null);
  const [discoverySummary, setDiscoverySummary] = useState<TestDiscoverySummary | null>(null);
  const [prioritizedTests, setPrioritizedTests] = useState<PrioritizedTest[]>([]);
  const [regressionPlan, setRegressionPlan] = useState<RegressionPlan | null>(null);

  const [generatedCases, setGeneratedCases] = useState<GeneratedTestCase[]>([]);
  const [casesGenerationMode, setCasesGenerationMode] = useState<string | undefined>(undefined);
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null);

  const [generatedCode, setGeneratedCode] = useState<TestCodeArtifact[]>([]);
  const [selectedCodeId, setSelectedCodeId] = useState<string | null>(null);

  const [loading, setLoading] = useState(true);
  const [discovering, setDiscovering] = useState(false);
  const [creatingPlan, setCreatingPlan] = useState(false);
  const [generatingCases, setGeneratingCases] = useState(false);
  const [generatingCode, setGeneratingCode] = useState(false);
  const [confirmGenerateCases, setConfirmGenerateCases] = useState(false);
  const [confirmGenerateCode, setConfirmGenerateCode] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastMessage | null>(null);

  const loadAll = useCallback(async () => {
    if (!Number.isFinite(id) || id <= 0) {
      setError('Invalid analysis ID');
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const [
        strategyRes,
        discoveredRes,
        mappingsRes,
        gapsRes,
        summaryRes,
        prioritizedRes,
        plansRes,
        casesRes,
        codeRes,
      ] = await Promise.allSettled([
        testStrategyService.getTestStrategy(id),
        testDiscoveryService.getDiscoveredTests(id),
        testDiscoveryService.getTestMappings(id),
        testDiscoveryService.getCoverageGaps(id),
        testDiscoveryService.getSummary(id),
        testPrioritizationService.getPrioritizedTests(id),
        testPrioritizationService.listRegressionPlans(id),
        testCaseGenerationService.getGeneratedTestCases(id),
        testCodeGenerationService.getGeneratedTestCode(id),
      ]);

      setStrategy(strategyRes.status === 'fulfilled' ? strategyRes.value : null);
      setDiscoveredTests(
        discoveredRes.status === 'fulfilled' ? discoveredRes.value.items : [],
      );
      setMappings(mappingsRes.status === 'fulfilled' ? mappingsRes.value.items : []);
      setCoverageGaps(gapsRes.status === 'fulfilled' ? gapsRes.value.items : null);
      setDiscoverySummary(summaryRes.status === 'fulfilled' ? summaryRes.value : null);
      setPrioritizedTests(
        prioritizedRes.status === 'fulfilled' ? prioritizedRes.value.items : [],
      );
      setRegressionPlan(
        plansRes.status === 'fulfilled' && plansRes.value.items.length > 0
          ? plansRes.value.items[0]
          : null,
      );

      if (casesRes.status === 'fulfilled') {
        setGeneratedCases(casesRes.value.test_cases);
        setCasesGenerationMode(casesRes.value.generation_mode);
        setSelectedCaseId((prev) =>
          prev && casesRes.value.test_cases.some((c) => c.test_case_id === prev)
            ? prev
            : (casesRes.value.test_cases[0]?.test_case_id ?? null),
        );
      } else {
        setGeneratedCases([]);
      }

      if (codeRes.status === 'fulfilled') {
        setGeneratedCode(codeRes.value.artifacts);
        setSelectedCodeId((prev) =>
          prev && codeRes.value.artifacts.some((a) => a.generated_code_id === prev)
            ? prev
            : (codeRes.value.artifacts[0]?.generated_code_id ?? null),
        );
      } else {
        setGeneratedCode([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load test intelligence.');
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleDiscoverTests = async () => {
    if (!Number.isFinite(id) || id <= 0 || discovering) return;
    setDiscovering(true);
    try {
      const res = await testDiscoveryService.discoverTests(id);
      setDiscoveredTests(res.output.discovered_tests);
      setMappings(res.output.mappings);
      setCoverageGaps(res.output.coverage_gaps);
      setDiscoverySummary(res.summary);
      setToast({
        type: 'success',
        message: `Discovered ${res.summary.total_discovered_tests} existing tests.`,
      });
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Test discovery failed.',
      });
    } finally {
      setDiscovering(false);
    }
  };

  const handleCreatePlan = async (payload: PrioritizeTestsRequest) => {
    if (!Number.isFinite(id) || id <= 0 || creatingPlan) return;
    setCreatingPlan(true);
    try {
      const plan = await testPrioritizationService.prioritizeTests(id, payload);
      setRegressionPlan(plan);
      setPrioritizedTests(plan.plan.prioritized_tests);
      setToast({
        type: 'success',
        message: `Regression plan #${plan.plan_id} created (${plan.summary.total_selected_tests} selected).`,
      });
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Failed to create regression plan.',
      });
    } finally {
      setCreatingPlan(false);
    }
  };

  const refreshGeneratedCases = async () => {
    if (!Number.isFinite(id) || id <= 0) return;
    try {
      const res = await testCaseGenerationService.getGeneratedTestCases(id);
      setGeneratedCases(res.test_cases);
      setCasesGenerationMode(res.generation_mode);
      setSelectedCaseId((prev) =>
        prev && res.test_cases.some((c) => c.test_case_id === prev)
          ? prev
          : (res.test_cases[0]?.test_case_id ?? null),
      );
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Unable to refresh generated test cases.',
      });
    }
  };

  const refreshGeneratedCode = async () => {
    if (!Number.isFinite(id) || id <= 0) return;
    try {
      const res = await testCodeGenerationService.getGeneratedTestCode(id);
      setGeneratedCode(res.artifacts);
      setSelectedCodeId((prev) =>
        prev && res.artifacts.some((a) => a.generated_code_id === prev)
          ? prev
          : (res.artifacts[0]?.generated_code_id ?? null),
      );
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Unable to refresh generated test code.',
      });
    }
  };

  const handleGenerateCases = async () => {
    if (!Number.isFinite(id) || id <= 0 || generatingCases) return;
    setConfirmGenerateCases(false);
    setGeneratingCases(true);
    try {
      await testCaseGenerationService.generateTestCases(id);
      await refreshGeneratedCases();
      setToast({
        type: 'success',
        message: 'Generated structured test cases. Human review is required before approval.',
      });
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Test case generation failed.',
      });
    } finally {
      setGeneratingCases(false);
    }
  };

  const handleGenerateCode = async () => {
    if (!Number.isFinite(id) || id <= 0 || generatingCode) return;
    setConfirmGenerateCode(false);
    setGeneratingCode(true);
    try {
      await testCodeGenerationService.generateTestCode(id);
      await refreshGeneratedCode();
      setToast({
        type: 'success',
        message: 'Generated test code artifacts. Review and explicit approval required before execution.',
      });
    } catch (err) {
      setToast({
        type: 'error',
        message: err instanceof Error ? err.message : 'Test code generation failed.',
      });
    } finally {
      setGeneratingCode(false);
    }
  };

  const selectedCase = useMemo(
    () => generatedCases.find((c) => c.test_case_id === selectedCaseId) ?? null,
    [generatedCases, selectedCaseId],
  );

  const tabs: Array<{ id: TestTab; label: string }> = [
    { id: 'strategy', label: 'Test Strategy' },
    { id: 'discovery', label: `Test Discovery (${discoveredTests.length})` },
    { id: 'gaps', label: `Coverage Gaps (${coverageGaps?.length ?? 0})` },
    { id: 'prioritization', label: `Test Prioritization (${prioritizedTests.length})` },
    { id: 'regression', label: 'Regression Plan' },
    { id: 'generated_cases', label: `Generated Test Cases (${generatedCases.length})` },
    { id: 'generated_code', label: `Generated Test Code (${generatedCode.length})` },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title={`Test Intelligence (Analysis #${analysisId ?? ''})`}
        description="Test strategy recommendations, repository test discovery, coverage gaps, regression planning, and generated test artifacts."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {Number.isFinite(id) && id > 0 && (
              <>
                <Link
                  to={`/analysis/${id}`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Analysis #{id}
                </Link>
                <Link
                  to={`/analysis/${id}/impact`}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
                >
                  <ShieldAlert className="h-3.5 w-3.5" />
                  Impact &amp; Risk
                </Link>
              </>
            )}
            <Button variant="secondary" disabled={loading} onClick={() => void loadAll()}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
          </div>
        }
      />

      <ToastNotification toast={toast} onDismiss={() => setToast(null)} />

      {loading ? (
        <Card>
          <SkeletonLoader lines={6} />
        </Card>
      ) : error ? (
        <ErrorState title="Failed to load test intelligence" message={error} onRetry={loadAll} />
      ) : (
        <>
          <TestIntelligenceSummary
            strategy={strategy}
            discoverySummary={discoverySummary}
            coverageGaps={coverageGaps}
            regressionPlan={regressionPlan}
          />

          <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2">
            {tabs.map((tab) => (
              <Button
                key={tab.id}
                variant={activeTab === tab.id ? 'primary' : 'ghost'}
                onClick={() => setActiveTab(tab.id)}
              >
                {tab.label}
              </Button>
            ))}
          </div>

          {activeTab === 'strategy' && <TestStrategyPanel strategy={strategy} />}

          {activeTab === 'discovery' && (
            <div className="space-y-6">
              <TestDiscoveryPanel
                tests={discoveredTests}
                discovering={discovering}
                onDiscoverTests={() => void handleDiscoverTests()}
              />
              <TestSourceMappingPanel
                analysisId={id}
                mappings={mappings}
                discoveredTests={discoveredTests}
              />
            </div>
          )}

          {activeTab === 'gaps' && (
            <CoverageGapPanel gaps={coverageGaps ?? []} summary={discoverySummary} />
          )}

          {activeTab === 'prioritization' && <TestPrioritizationPanel tests={prioritizedTests} />}

          {activeTab === 'regression' && (
            <RegressionPlanPanel
              plan={regressionPlan}
              creating={creatingPlan}
              onCreatePlan={(payload) => void handleCreatePlan(payload)}
            />
          )}

          {activeTab === 'generated_cases' && (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
              <div className="lg:col-span-6">
                <TestCaseGenerationPanel
                  testCases={generatedCases}
                  generationMode={casesGenerationMode}
                  selectedCaseId={selectedCaseId}
                  onSelectCase={(tc) => setSelectedCaseId(tc.test_case_id)}
                  onGenerateTestCases={() => setConfirmGenerateCases(true)}
                  onRefresh={() => void refreshGeneratedCases()}
                  generating={generatingCases}
                />
              </div>
              <div className="lg:col-span-6">
                <TestCaseDetailsPanel testCase={selectedCase} />
              </div>
            </div>
          )}

          {activeTab === 'generated_code' && (
            <TestCodeGenerationPanel
              artifacts={generatedCode}
              selectedCodeId={selectedCodeId}
              onSelectArtifact={(a) => setSelectedCodeId(a.generated_code_id)}
              onGenerateTestCode={() => setConfirmGenerateCode(true)}
              onRefresh={() => void refreshGeneratedCode()}
              generating={generatingCode}
            />
          )}
        </>
      )}

      <ConfirmationDialog
        open={confirmGenerateCases}
        title="Generate Test Cases"
        description="Run the Test Case Generation Agent to create structured test cases for this analysis. Generated test cases require human review and are never auto-approved."
        confirmLabel="Generate Test Cases"
        onCancel={() => setConfirmGenerateCases(false)}
        onConfirm={() => void handleGenerateCases()}
      />

      <ConfirmationDialog
        open={confirmGenerateCode}
        title="Generate Test Code"
        description="Run the Test Code Generation Agent to convert generated test cases into pytest code artifacts. Generated code is not executed automatically."
        confirmLabel="Generate Test Code"
        onCancel={() => setConfirmGenerateCode(false)}
        onConfirm={() => void handleGenerateCode()}
      />
    </div>
  );
};
