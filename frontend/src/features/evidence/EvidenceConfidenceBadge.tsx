import React from 'react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import type { EvidenceStrength } from '../../types/models';

export interface EvidenceConfidenceBadgeProps {
  classification: EvidenceStrength;
  confidence?: number;
}

const CLASSIFICATION_VARIANT: Record<string, BadgeVariant> = {
  strong: 'success',
  moderate: 'info',
  weak: 'warning',
  insufficient: 'error',
  conflicting: 'error',
};

export const EvidenceConfidenceBadge: React.FC<EvidenceConfidenceBadgeProps> = ({
  classification,
  confidence,
}) => {
  const label =
    confidence != null ? `${classification} (${confidence.toFixed(0)}%)` : classification;
  return (
    <Badge
      label={label}
      variant={CLASSIFICATION_VARIANT[classification.toLowerCase()] ?? 'neutral'}
    />
  );
};
