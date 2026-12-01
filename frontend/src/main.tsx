import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";
import "./styles.css";
import Home from "./pages/Home";
import JobPage from "./pages/JobPage";
import ReportPage from "./pages/ReportPage";

function Layout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <header className="topbar">
        <Link to="/" className="brand">
          <span className="logo">◆</span> ChainTrace
        </Link>
        <span className="tagline">Explainable AML screening for crypto wallets</span>
        <a className="toplink" href="/api/docs" target="_blank" rel="noreferrer">API docs</a>
      </header>
      <main className="container">{children}</main>
      <footer className="footer">
        ChainTrace · reports are hashed and anchored on Ethereum for tamper-evidence · not financial or legal advice
      </footer>
    </>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Layout>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/jobs/:id" element={<JobPage />} />
          <Route path="/reports/:id" element={<ReportPage />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  </React.StrictMode>,
);
