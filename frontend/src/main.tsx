import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { createRoot } from "react-dom/client"
import { BrowserRouter } from "react-router-dom"
import { Toaster, toast } from "sonner"
import { MutationCache } from "@tanstack/react-query"
import App from "./App"
import { AuthGate } from "./components/Auth"
import "./index.css"

const client = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false, staleTime: 5_000 } },
  mutationCache: new MutationCache({ onError: (e) => toast.error(e.message, { duration: 8000 }) }),
})

createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}>
    <BrowserRouter><AuthGate><App /></AuthGate></BrowserRouter>
    <Toaster richColors position="bottom-right" />
  </QueryClientProvider>,
)
