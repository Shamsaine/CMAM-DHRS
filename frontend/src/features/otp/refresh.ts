import type { QueryClient } from "@tanstack/react-query";

/**
 * After a save, fetch every part of the OTP record again (admission, visits, attendance, checks)
 * and wait for the answers, including parts that no screen shows at this moment. The record then
 * opens with the new values instead of showing the old ones while it reloads. A failed reload
 * does not throw: the record page shows its own retry.
 */
export function refreshOtpRecord(queryClient: QueryClient, admissionId: string): Promise<void> {
  return queryClient.invalidateQueries({ queryKey: ["otp", admissionId] }, { throwOnError: false }).then(() =>
    queryClient.refetchQueries({ queryKey: ["otp", admissionId], type: "all" }, { throwOnError: false }),
  );
}
