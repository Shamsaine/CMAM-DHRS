import { createBrowserRouter, Navigate, type RouteObject } from "react-router";
import { LoginPage } from "../features/auth/LoginPage";
import { HomePage } from "../features/home/HomePage";
import { AssessmentPage } from "../features/assessment/AssessmentPage";
import { DefaultersPage } from "../features/defaulters/DefaultersPage";
import { ExitPage } from "../features/exits/ExitPage";
import { FollowUpPage } from "../features/follow-up/FollowUpPage";
import { AdmissionHomeVisitsPage, HomeVisitNewPage, HomeVisitPage } from "../features/home-visits/HomeVisitPages";
import { InDevelopmentPage, NotFoundPage } from "../features/misc/pages";
import { AdmissionCorrectPage } from "../features/otp/AdmissionCorrectPage";
import { PatientEditPage } from "../features/patients/PatientEditPage";
import { ProfilePage } from "../features/profile/ProfilePage";
import { ReceivePage } from "../features/transfers/ReceivePage";
import {
  AdmissionTransfersPage,
  ReturnToOtpPage,
  TransferCorrectPage,
  TransferNewPage,
  TransferSlipPage,
  TransfersPage,
} from "../features/transfers/TransferPages";
import { TreatmentNewPage, TreatmentPage, TreatmentsPage } from "../features/treatments/TreatmentsPage";
import { AdmissionPage } from "../features/otp/AdmissionPage";
import { OtpRecordPage } from "../features/otp/OtpRecordPage";
import { PatientPage } from "../features/patients/PatientPage";
import { PatientsPage } from "../features/patients/PatientsPage";
import { RegisterPage } from "../features/patients/RegisterPage";
import { SitesPage } from "../features/sites/SitesPage";
import { VisitCorrectPage, VisitNewPage } from "../features/visits/VisitNewPage";
import { VisitPage } from "../features/visits/VisitPage";
import { ChecksPage } from "../features/warnings/ChecksPage";
import { AppLayout } from "./AppLayout";
import { SessionGate } from "./SessionGate";

export const routes: RouteObject[] = [
  {
    Component: SessionGate,
    children: [
      { path: "/", element: <Navigate to="/app" replace /> },
      { path: "/login", Component: LoginPage },
      {
        path: "/app",
        Component: AppLayout,
        children: [
          { index: true, Component: HomePage },
          { path: "sites", Component: SitesPage },
          { path: "patients", Component: PatientsPage },
          { path: "patients/new", Component: RegisterPage },
          { path: "patients/:patientId", Component: PatientPage },
          { path: "patients/:patientId/edit", Component: PatientEditPage },
          { path: "patients/:patientId/admissions/new", Component: AdmissionPage },
          { path: "otp/:admissionId", Component: OtpRecordPage },
          { path: "otp/:admissionId/correct", Component: AdmissionCorrectPage },
          { path: "otp/:admissionId/checks", Component: ChecksPage },
          { path: "otp/:admissionId/visits/new", Component: VisitNewPage },
          { path: "otp/:admissionId/visits/:visitId", Component: VisitPage },
          { path: "otp/:admissionId/visits/:visitId/correct", Component: VisitCorrectPage },
          { path: "otp/:admissionId/assessment", Component: AssessmentPage },
          { path: "otp/:admissionId/treatments", Component: TreatmentsPage },
          { path: "otp/:admissionId/treatments/new", Component: TreatmentNewPage },
          { path: "otp/:admissionId/treatments/:treatmentId", Component: TreatmentPage },
          { path: "otp/:admissionId/home-visits", Component: AdmissionHomeVisitsPage },
          { path: "otp/:admissionId/home-visits/new", Component: HomeVisitNewPage },
          { path: "otp/:admissionId/transfers", Component: AdmissionTransfersPage },
          { path: "otp/:admissionId/transfers/new", Component: TransferNewPage },
          { path: "otp/:admissionId/exit", Component: ExitPage },
          { path: "home-visits/:homeVisitId", Component: HomeVisitPage },
          { path: "follow-up", Component: FollowUpPage },
          { path: "transfers", Component: TransfersPage },
          { path: "transfers/:transferId", Component: TransferSlipPage },
          { path: "transfers/:transferId/receive", Component: ReceivePage },
          { path: "transfers/:transferId/return", Component: ReturnToOtpPage },
          { path: "transfers/:transferId/correct", Component: TransferCorrectPage },
          { path: "defaulters", Component: DefaultersPage },
          { path: "profile", Component: ProfilePage },
          { path: "in-development", Component: InDevelopmentPage },
          { path: "*", Component: NotFoundPage },
        ],
      },
      { path: "*", element: <Navigate to="/app" replace /> },
    ],
  },
];

export function createRouter() {
  return createBrowserRouter(routes);
}
