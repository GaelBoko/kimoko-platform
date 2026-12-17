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

const pageRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/pages/$pageId",
  component: function PageRoute() {
    const { pageId } = pageRoute.useParams();
    return <PageEditor key={pageId} pageId={pageId} />;
  },
});

const routeTree = rootRoute.addChildren([
  homeRoute,
  membersRoute,
  documentsRoute,
  documentRoute,
  pageRoute,
]);

export const createAppRouter = () => createRouter({ routeTree });

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof createAppRouter>;
  }
}
