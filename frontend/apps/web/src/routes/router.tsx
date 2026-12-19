// One route per screen (ARCHITECTURE.md §16.2). Code-based route tree: the frame (Workspace)
// is the root, each screen renders in its outlet.
import {
  createRootRoute,
  createRoute,
  createRouter,
  lazyRouteComponent,
} from "@tanstack/react-router";

import { DocumentsScreen } from "../features/documents/DocumentsScreen";
import { HomeScreen } from "../features/session/HomeScreen";
import { NotFoundScreen } from "../features/session/NotFoundScreen";
import { Workspace } from "../features/session/Workspace";

const rootRoute = createRootRoute({
  component: Workspace,
  notFoundComponent: NotFoundScreen,
});

const homeRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: HomeScreen,
});
const membersRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/members",
  // Screens other than "Mes documents" (the entry point) load on demand: a smaller first bundle.
  component: lazyRouteComponent(() => import("../features/session/MembersRoute"), "MembersRoute"),
});
const documentsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/documents",
  component: DocumentsScreen,
});
const DocumentScreen = lazyRouteComponent(
  () => import("../features/documents/DocumentScreen"),
  "DocumentScreen",
);
const TimelineScreen = lazyRouteComponent(
  () => import("../features/documents/TimelineScreen"),
  "TimelineScreen",
);
const PageEditor = lazyRouteComponent(
  () => import("../features/documents/PageEditor"),
  "PageEditor",
);

const documentRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/documents/$documentId",
  component: function DocumentRoute() {
    const { documentId } = documentRoute.useParams();
    return <DocumentScreen key={documentId} documentId={documentId} />;
  },
});

const timelineRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/documents/$documentId/timeline",
  component: function TimelineRoute() {
    const { documentId } = timelineRoute.useParams();
    return <TimelineScreen key={documentId} documentId={documentId} />;
  },
});

const pageRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/pages/$pageId",
  component: function PageRoute() {
    const { pageId } = pageRoute.useParams();
    return <PageEditor key={pageId} pageId={pageId} />;
  },
});

const ImportScreen = lazyRouteComponent(
  () => import("../features/imports/ImportScreen"),
  "ImportScreen",
);
const ImportStart = lazyRouteComponent(
  () => import("../features/imports/ImportStart"),
  "ImportStart",
);

// `/imports/new` (a new document) or `/imports/new?document=<id>` (added to the end of one).
const importStartRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/imports/new",
  validateSearch: (search: Record<string, unknown>): { document?: string } =>
    typeof search.document === "string" && search.document !== ""
      ? { document: search.document }
      : {},
  component: function ImportStartRoute() {
    const { document } = importStartRoute.useSearch();
    return <ImportStart key={document ?? "new"} documentId={document} />;
  },
});

const importRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/imports/$importId",
  component: function ImportRoute() {
    const { importId } = importRoute.useParams();
    return <ImportScreen key={importId} importId={importId} />;
  },
});

const routeTree = rootRoute.addChildren([
  homeRoute,
  membersRoute,
  documentsRoute,
  documentRoute,
  timelineRoute,
  pageRoute,
  importStartRoute,
  importRoute,
]);

export const createAppRouter = () => createRouter({ routeTree });

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof createAppRouter>;
  }
}
