import { createBrowserRouter, Navigate } from 'react-router-dom'

import { AppLayout } from '@/components/layout/AppLayout'
import { PagePlaceholder } from '@/components/PagePlaceholder'
import { AgentsPage } from '@/features/agents/AgentsPage'
import { AuditPage } from '@/features/audit/AuditPage'
import { ApprovalsPage } from '@/features/approvals/ApprovalsPage'
import { AssistantPage } from '@/features/assistant/AssistantPage'
import { WorkflowsPage } from '@/features/workflows/WorkflowsPage'
import { LoginPage } from '@/features/auth/LoginPage'
import { RequireAuth } from '@/features/auth/RequireAuth'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { DocumentReviewPage } from '@/features/documents/DocumentReviewPage'
import { EvaluationPage } from '@/features/evaluation/EvaluationPage'
import { DocumentsPage } from '@/features/documents/DocumentsPage'
import { PropertyFormPage } from '@/features/properties/PropertyFormPage'
import { PropertyDetailPage } from '@/features/properties/PropertyDetailPage'
import { PropertiesPage } from '@/features/properties/PropertiesPage'
import { SettingsPage } from '@/features/sections/SectionPages'

import { navItems } from './navigation'

function pageFor(path: string, label: string, description: string) {
  switch (path) {
    case 'dashboard':
      return <DashboardPage />
    case 'properties':
      return <PropertiesPage />
    case 'documents':
      return <DocumentsPage />
    case 'assistant':
      return <AssistantPage />
    case 'workflows':
      return <WorkflowsPage />
    case 'agents':
      return <AgentsPage />
    case 'approvals':
      return <ApprovalsPage />
    case 'evaluation':
      return <EvaluationPage />
    case 'audit':
      return <AuditPage />
    case 'settings':
      return <SettingsPage />
    default:
      return <PagePlaceholder title={label} description={description} />
  }
}

export const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  {
    // Everything inside this group requires a signed-in user.
    element: <RequireAuth />,
    children: [
      {
        path: '/',
        element: <AppLayout />,
        children: [
          { index: true, element: <Navigate to="/dashboard" replace /> },
          { path: 'documents/:documentId/review', element: <DocumentReviewPage /> },
          { path: 'properties/new', element: <PropertyFormPage /> },
          { path: 'properties/:propertyId/edit', element: <PropertyFormPage /> },
          { path: 'properties/:propertyId', element: <PropertyDetailPage /> },
          ...navItems.map((item) => ({
            path: item.path,
            element: pageFor(item.path, item.label, item.description),
          })),
        ],
      },
    ],
  },
])