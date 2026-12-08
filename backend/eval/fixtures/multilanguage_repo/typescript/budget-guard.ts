export type UsageEstimate = {
  tenantId: string;
  estimatedCostUsd: number;
  remainingBudgetUsd: number;
};

export function reserveModelBudget(estimate: UsageEstimate): void {
  if (!Number.isFinite(estimate.estimatedCostUsd) || estimate.estimatedCostUsd < 0) {
    throw new Error("invalid usage estimate");
  }
  if (estimate.estimatedCostUsd > estimate.remainingBudgetUsd) {
    throw new Error("tenant model budget exceeded");
  }
}
