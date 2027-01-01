import { useState } from "react";

function ReportSubscribe() {
  const [email, setEmail] = useState("");
  const [status, setStatus] = useState("idle");
  const [message, setMessage] = useState("");

  async function handleSubmit(event) {
    event.preventDefault();
    const value = email.trim();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(value) || value.length > 254) {
      setStatus("error");
      setMessage("Enter a valid email address.");
      return;
    }
    setStatus("submitting");
    setMessage("");
    try {
      const response = await fetch("/report/subscribe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: value }),
      });
      const data = await response.json().catch(() => ({}));
      if (response.ok && data.ok) {
        setStatus("success");
        setMessage(
          data.message ||
            "You're subscribed. Check your inbox for a welcome email.",
        );
        setEmail("");
      } else {
        setStatus("error");
        setMessage(
          data.message || "Could not subscribe right now. Please try again.",
        );
      }
    } catch {
      setStatus("error");
      setMessage("Could not subscribe right now. Please try again.");
    }
  }

  return (
    <section id="subscribe" className="report-subscribe">
      <div>
        <h2>Get PyPIMap reports and updates by email</h2>
        <p className="report-subscribe-note">
          Monthly reports, new features, and dataset updates. No spam.
          Unsubscribe anytime.
        </p>
      </div>
      <form className="report-subscribe-form" onSubmit={handleSubmit} noValidate>
        <label className="report-sr-only" htmlFor="report-email">
          Email address
        </label>
        <input
          id="report-email"
          type="email"
          className="report-input"
          placeholder="you@example.com"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          disabled={status === "submitting"}
          autoComplete="email"
        />
        <button
          type="submit"
          className="report-btn-primary"
          disabled={status === "submitting"}
        >
          {status === "submitting" ? "Subscribing..." : "Subscribe"}
        </button>
      </form>
      {message && (
        <p
          className={`report-subscribe-message report-subscribe-message--${status}`}
          role={status === "error" ? "alert" : "status"}
        >
          {message}
        </p>
      )}
    </section>
  );
}

export default ReportSubscribe;
