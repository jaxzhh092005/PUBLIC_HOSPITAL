(() => {
  const dateInput = document.getElementById("id_date");
  const status = document.getElementById("slot-availability-status");
  const schedule = document.querySelector("[data-slot-availability-url]");

  if (!dateInput || !status || !schedule) return;

  let latestRequest = 0;
  const checkSlots = async (showChecking = true) => {
    const requestId = ++latestRequest;
    if (!dateInput.value) {
      status.textContent = "Choose a date to check remaining patient slots.";
      return;
    }

    if (showChecking) {
      status.textContent = "Checking available patient slots...";
    }
    try {
      const url = new URL(schedule.dataset.slotAvailabilityUrl, window.location.origin);
      url.searchParams.set("date", dateInput.value);
      const response = await fetch(url, {
        cache: "no-store",
        headers: { Accept: "application/json" },
      });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.error || "Unable to check slot availability.");
      }
      if (requestId !== latestRequest) return;

      const remaining = Number(data.remaining_slots);
      status.textContent = remaining === 1
        ? "1 patient slot remaining for this date."
        : `${remaining} patient slots remaining for this date.`;
    } catch (error) {
      if (requestId !== latestRequest) return;
      status.textContent = error instanceof Error
        ? error.message
        : "Unable to check slot availability. Please try again.";
    }
  };

  dateInput.addEventListener("change", () => checkSlots());
  checkSlots();
  window.setInterval(() => checkSlots(false), 5000);
})();
