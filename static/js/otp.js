document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("[data-otp-form]");
  if (!form) return;
  const email = form.querySelector('[name="email"]');
  const button = form.querySelector("[data-otp-request]");
  const status = form.querySelector("[data-otp-status]");
  button.addEventListener("click", async () => {
    if (!email.reportValidity()) return;
    button.disabled = true;
    status.textContent = "Sending code…";
    const data = new FormData();
    data.append("email", email.value.trim());
    data.append("purpose", form.dataset.otpPurpose);
    try {
      const response = await fetch(form.dataset.otpUrl, {method: "POST", headers: {"X-CSRFToken": form.querySelector('[name="csrfmiddlewaretoken"]').value}, body: data});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Unable to send the code.");
      status.textContent = result.message;
      let remaining = 60;
      button.textContent = `Resend in ${remaining}s`;
      const timer = setInterval(() => {
        remaining -= 1;
        if (remaining <= 0) { clearInterval(timer); button.disabled = false; button.textContent = "Resend OTP"; }
        else button.textContent = `Resend in ${remaining}s`;
      }, 1000);
    } catch (error) { status.textContent = error.message || "Unable to send the code. Please try again."; button.disabled = false; }
  });
});
