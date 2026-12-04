import { httpClient } from '@/lib/api/httpClient';

export type SimulatorClinicDetails = {
  name: string;
  autoDetectEnabled: boolean;
};

interface SimulatorOrgApiResponse {
  name?: string;
  ai_language_mode?: string | null;
}

export async function fetchSimulatorClinicDetails(orgId: string): Promise<SimulatorClinicDetails> {
  const orgData = await httpClient.get<SimulatorOrgApiResponse>(`/api/v1/org/${orgId}`, { orgId });
  return {
    name: orgData.name || 'Healthcare Clinic',
    autoDetectEnabled: orgData.ai_language_mode !== 'monolingual',
  };
}
