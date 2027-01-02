import type { ComponentType } from "react";
import { createBrowserRouter, Navigate, type RouteObject } from "react-router";
import { LoadingState } from "../components/Feedback";
import { AppLayout } from "./AppLayout";
import { SessionGate } from "./SessionGate";

// Every page is loaded when it is first opened, so the sign-in page loads little and no file of
// the build is large. The session shell (SessionGate, AppLayout) stays in the first file.
function page(load: () => Promise<Record<string, unknown>>, name: string): Pick<RouteObject, "lazy"> {
  return { lazy: async () => ({ Component: (await load())[name] as ComponentType }) };
}

export const routes: RouteObject[] = [
  {
    Component: SessionGate,
    hydrateFallbackElement: <LoadingState />,
    children: [
      { path: "/", element: <Navigate to="/app" replace /> },
      { path: "/login", ...page(() => import("../features/auth/LoginPage"), "LoginPage") },
      {
        path: "/app",
        Component: AppLayout,
        children: [
          { index: true, ...page(() => import("../features/home/HomePage"), "HomePage") },
          { path: "sites", ...page(() => import("../features/sites/SitesPage"), "SitesPage") },
          { path: "patients", ...page(() => import("../features/patients/PatientsPage"), "PatientsPage") },
          { path: "patients/new", ...page(() => import("../features/patients/RegisterPage"), "RegisterPage") },
          { path: "patients/:patientId", ...page(() => import("../features/patients/PatientPage"), "PatientPage") },
          { path: "patients/:patientId/edit", ...page(() => import("../features/patients/PatientEditPage"), "PatientEditPage") },
          { path: "patients/:patientId/admissions/new", ...page(() => import("../features/otp/AdmissionPage"), "AdmissionPage") },
          { path: "otp/:admissionId", ...page(() => import("../features/otp/OtpRecordPage"), "OtpRecordPage") },
          { path: "otp/:admissionId/correct", ...page(() => import("../features/otp/AdmissionCorrectPage"), "AdmissionCorrectPage") },
          { path: "otp/:admissionId/checks", ...page(() => import("../features/warnings/ChecksPage"), "ChecksPage") },
          { path: "otp/:admissionId/visits/new", ...page(() => import("../features/visits/VisitNewPage"), "VisitNewPage") },
          { path: "otp/:admissionId/visits/:visitId", ...page(() => import("../features/visits/VisitPage"), "VisitPage") },
          { path: "otp/:admissionId/visits/:visitId/correct", ...page(() => import("../features/visits/VisitNewPage"), "VisitCorrectPage") },
          { path: "otp/:admissionId/assessment", ...page(() => import("../features/assessment/AssessmentPage"), "AssessmentPage") },
          { path: "otp/:admissionId/treatments", ...page(() => import("../features/treatments/TreatmentsPage"), "TreatmentsPage") },
          { path: "otp/:admissionId/treatments/new", ...page(() => import("../features/treatments/TreatmentsPage"), "TreatmentNewPage") },
          { path: "otp/:admissionId/treatments/:treatmentId", ...page(() => import("../features/treatments/TreatmentsPage"), "TreatmentPage") },
          { path: "otp/:admissionId/home-visits", ...page(() => import("../features/home-visits/HomeVisitPages"), "AdmissionHomeVisitsPage") },
          { path: "otp/:admissionId/home-visits/new", ...page(() => import("../features/home-visits/HomeVisitPages"), "HomeVisitNewPage") },
          { path: "otp/:admissionId/transfers", ...page(() => import("../features/transfers/TransferPages"), "AdmissionTransfersPage") },
          { path: "otp/:admissionId/transfers/new", ...page(() => import("../features/transfers/TransferPages"), "TransferNewPage") },
          { path: "otp/:admissionId/exit", ...page(() => import("../features/exits/ExitPage"), "ExitPage") },
          { path: "home-visits/:homeVisitId", ...page(() => import("../features/home-visits/HomeVisitPages"), "HomeVisitPage") },
          { path: "follow-up", ...page(() => import("../features/follow-up/FollowUpPage"), "FollowUpPage") },
          { path: "transfers", ...page(() => import("../features/transfers/TransferPages"), "TransfersPage") },
          { path: "transfers/:transferId", ...page(() => import("../features/transfers/TransferPages"), "TransferSlipPage") },
          { path: "transfers/:transferId/receive", ...page(() => import("../features/transfers/ReceivePage"), "ReceivePage") },
          { path: "transfers/:transferId/return", ...page(() => import("../features/transfers/TransferPages"), "ReturnToOtpPage") },
          { path: "transfers/:transferId/correct", ...page(() => import("../features/transfers/TransferPages"), "TransferCorrectPage") },
          { path: "reports", ...page(() => import("../features/reports/ReportPage"), "ReportPage") },
          { path: "reports/children", ...page(() => import("../features/reports/ChildrenPage"), "ChildrenPage") },
          { path: "reports/print", ...page(() => import("../features/reports/PrintPage"), "PrintPage") },
          { path: "reports/overview", ...page(() => import("../features/reports/OverviewPage"), "OverviewPage") },
          { path: "defaulters", ...page(() => import("../features/defaulters/DefaultersPage"), "DefaultersPage") },
          { path: "profile", ...page(() => import("../features/profile/ProfilePage"), "ProfilePage") },
          { path: "in-development", ...page(() => import("../features/misc/pages"), "InDevelopmentPage") },
          { path: "*", ...page(() => import("../features/misc/pages"), "NotFoundPage") },
        ],
      },
      { path: "*", element: <Navigate to="/app" replace /> },
    ],
  },
];

export function createRouter() {
  return createBrowserRouter(routes);
}
