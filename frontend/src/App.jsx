
import { useEffect, useRef, useState } from "react";
import "./App.css";

const API = "http://127.0.0.1:8000";

const languages = [
  { code: "en-IN", name: "English (India)" },
  { code: "kn-IN", name: "Kannada" },
  { code: "hi-IN", name: "Hindi" },
  { code: "ta-IN", name: "Tamil" },
  { code: "te-IN", name: "Telugu" },
];

const styles = {
  page: { maxWidth: 1150, margin: "auto", padding: 20, fontFamily: "Arial, sans-serif", color: "#202938" },
  panel: { background: "#fff", padding: 20, borderRadius: 12, marginTop: 18, boxShadow: "0 2px 10px #00000012" },
  button: { padding: "10px 16px", border: 0, borderRadius: 7, cursor: "pointer", background: "#2563eb", color: "white", margin: 4 },
  input: { padding: 10, border: "1px solid #ccd2dc", borderRadius: 6, margin: 5, maxWidth: "100%" },
  table: { width: "100%", borderCollapse: "collapse", marginTop: 12 },
  cell: { padding: 10, borderBottom: "1px solid #e5e7eb", textAlign: "left" },
};

function clean(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function speak(message, language = "en-IN") {
  if (!("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(message);
  utterance.lang = language;
  utterance.rate = 0.92;
  window.speechSynthesis.speak(utterance);
}

function App() {
  const [section, setSection] = useState("dashboard");
  const [language, setLanguage] = useState("en-IN");
  const [listening, setListening] = useState(false);
  const [recognized, setRecognized] = useState("");
  const [message, setMessage] = useState("Welcome to MediVoice AI.");
  const [dashboard, setDashboard] = useState({});
  const [medicines, setMedicines] = useState([]);
  const [inventory, setInventory] = useState([]);
  const [expiry, setExpiry] = useState([]);
  const [search, setSearch] = useState("");
  const [searchResults, setSearchResults] = useState([]);
  const [draft, setDraft] = useState([]);
  const [discount, setDiscount] = useState("0");
  const [billActive, setBillActive] = useState(false);
  const [invoice, setInvoice] = useState(null);
  const [invoiceSearch, setInvoiceSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const recognitionRef = useRef(null);
  const busyRef = useRef(false);

  async function request(path, options = {}) {
    const response = await fetch(`${API}${path}`, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
    });

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
      throw new Error(data.detail || "Request failed. Please try again.");
    }

    return data;
  }

  async function loadDashboard() {
    try {
      setDashboard(await request("/api/dashboard"));
    } catch (error) {
      setMessage(error.message);
    }
  }

  async function loadInventory() {
    try {
      setInventory(await request("/api/inventory"));
    } catch (error) {
      setMessage(error.message);
    }
  }

  async function loadExpiry() {
    try {
      setExpiry(await request("/api/expiry"));
    } catch (error) {
      setMessage(error.message);
    }
  }

  async function loadMedicines() {
    try {
      setMedicines(await request("/api/medicines"));
    } catch (error) {
      setMessage(error.message);
    }
  }

  async function refreshAll() {
    await Promise.all([
      loadDashboard(),
      loadInventory(),
      loadExpiry(),
      loadMedicines(),
    ]);
  }

  useEffect(() => {
    refreshAll();
  }, []);

  function navigate(destination) {
    setSection(destination);
    if (destination === "dashboard") loadDashboard();
    if (destination === "inventory") loadInventory();
    if (destination === "expiry") loadExpiry();
    if (destination === "search") loadMedicines();
  }

  function say(messageText) {
    setMessage(messageText);
    speak(messageText, language);
  }

  function getMedicineFromSpeech(text) {
    const spoken = clean(text);
    const matches = medicines.filter((medicine) => {
      const name = clean(medicine.medicine_name);
      const brand = clean(medicine.brand_name);
      return (
        (name && spoken.includes(name)) ||
        (brand && spoken.includes(brand))
      );
    });

    if (matches.length === 1) return matches[0];

    // Do not guess a medicine from an unclear transcript.
    return null;
  }

  function getStock(medicineId) {
    return inventory
      .filter((row) => Number(row.medicine_id) === Number(medicineId))
      .reduce((total, row) => total + Number(row.quantity_remaining || 0), 0);
  }

  function getPrice(medicineId) {
    const row = inventory.find(
      (item) => Number(item.medicine_id) === Number(medicineId)
    );
    return row ? Number(row.mrp) : 0;
  }

  function addDraftItem(medicine, quantity) {
    if (!medicine || !quantity || quantity < 1) {
      say("Please repeat the medicine name and quantity.");
      return;
    }

    const available = getStock(medicine.id);

    if (available < quantity) {
      say(`Only ${available} units are currently listed in stock for ${medicine.medicine_name}.`);
      return;
    }

    setDraft((previous) => {
      const existing = previous.find(
        (item) => Number(item.medicine_id) === Number(medicine.id)
      );

      if (existing) {
        return previous.map((item) =>
          Number(item.medicine_id) === Number(medicine.id)
            ? { ...item, quantity: item.quantity + quantity }
            : item
        );
      }

      return [
        ...previous,
        {
          medicine_id: medicine.id,
          medicine_name: medicine.medicine_name,
          quantity,
          unit_price: getPrice(medicine.id),
        },
      ];
    });

    setInvoice(null);
    say(`Added ${quantity} ${medicine.medicine_name} to the draft bill.`);
  }

  function removeDraftItem(medicine) {
    setDraft((previous) =>
      previous.filter(
        (item) => Number(item.medicine_id) !== Number(medicine.id)
      )
    );
    say(`Removed ${medicine.medicine_name} from the draft bill.`);
  }

  function changeDraftQuantity(medicine, quantity) {
    if (!quantity || quantity < 1) {
      say("Please say a valid quantity.");
      return;
    }

    if (getStock(medicine.id) < quantity) {
      say("That quantity is higher than the listed available stock.");
      return;
    }

    setDraft((previous) =>
      previous.map((item) =>
        Number(item.medicine_id) === Number(medicine.id)
          ? { ...item, quantity }
          : item
      )
    );

    say(`Quantity updated for ${medicine.medicine_name}.`);
  }

  function getDraftTotals() {
    const subtotal = draft.reduce(
      (sum, item) => sum + item.quantity * item.unit_price,
      0
    );
    const discountValue = Math.max(0, Number(discount) || 0);

    return {
      subtotal,
      discount: discountValue,
      total: Math.max(0, subtotal - discountValue),
    };
  }

  function showDraft() {
    if (!draft.length) {
      say("There are no medicines in the draft bill.");
      return;
    }

    const totals = getDraftTotals();
    const details = draft
      .map((item) => `${item.medicine_name}, quantity ${item.quantity}`)
      .join(". ");

    const summary =
      `Draft bill. ${details}. ` +
      `Estimated subtotal ${totals.subtotal.toFixed(2)} rupees. ` +
      `Discount ${totals.discount.toFixed(2)} rupees. ` +
      `Estimated total ${totals.total.toFixed(2)} rupees. ` +
      "Please say confirm bill to save, or cancel bill to discard.";

    say(summary);
  }

  async function confirmBill() {
    if (busyRef.current || loading) return;

    if (!billActive || !draft.length) {
      say("There is no active draft bill to confirm. Say create bill first.");
      return;
    }

    const totals = getDraftTotals();

    if (totals.discount > totals.subtotal) {
      say("Discount cannot be greater than the bill subtotal.");
      return;
    }

    busyRef.current = true;
    setLoading(true);

    try {
      const result = await request("/api/billing", {
        method: "POST",
        body: JSON.stringify({
          customer_id: 1,
          discount: totals.discount,
          items: draft.map((item) => ({
            medicine_id: Number(item.medicine_id),
            quantity: Number(item.quantity),
          })),
        }),
      });

      setInvoice(result);
      setDraft([]);
      setDiscount("0");
      setBillActive(false);

      await refreshAll();

      const confirmation =
        `Bill created successfully. Invoice number ${result.invoice_number}. ` +
        `Final amount ${Number(result.final_amount).toFixed(2)} rupees.`;

      say(confirmation);
    } catch (error) {
      say(`Bill was not created. ${error.message}`);
    } finally {
      busyRef.current = false;
      setLoading(false);
    }
  }

  function cancelBill() {
    setDraft([]);
    setDiscount("0");
    setBillActive(false);
    setInvoice(null);
    say("Draft bill cancelled. No stock was deducted.");
  }

  function interpretBillingCommand(text) {
    const value = clean(text);

    if (
      /\b(create bill|start bill|new bill|begin bill|make a bill)\b/.test(value)
    ) {
      setDraft([]);
      setDiscount("0");
      setInvoice(null);
      setBillActive(true);
      setSection("billing");
      say("New draft bill started. Say add followed by a medicine name and quantity.");
      return true;
    }

    if (/\b(cancel bill|discard bill|clear bill)\b/.test(value)) {
      cancelBill();
      return true;
    }

    if (/\b(confirm bill|save bill|submit bill|yes confirm)\b/.test(value)) {
      confirmBill();
      return true;
    }

    if (/\b(show bill|read bill|review bill|bill summary)\b/.test(value)) {
      setSection("billing");
      showDraft();
      return true;
    }

    const discountMatch = value.match(
      /(?:apply|set|give)?\s*discount\s*(?:of|to|rupees|rs)?\s*(\d+(?:\.\d+)?)/
    );

    if (discountMatch) {
      if (!billActive) {
        say("Please say create bill before setting a discount.");
        return true;
      }

      const amount = Number(discountMatch[1]);
      setDiscount(String(amount));
      say(`Discount set to ${amount} rupees. Say show bill to review the total.`);
      return true;
    }

    const removeMatch = value.match(/^remove\s+(.+)$/);
    if (removeMatch) {
      const medicine = getMedicineFromSpeech(removeMatch[1]);
      if (!medicine) {
        say("I could not confidently identify that medicine. Please repeat its name.");
        return true;
      }
      removeDraftItem(medicine);
      return true;
    }

    const changeMatch = value.match(
      /(?:change|update|set)\s+(.+?)\s+quantity\s+(?:to\s+)?(\d+)/
    );

    if (changeMatch) {
      const medicine = getMedicineFromSpeech(changeMatch[1]);
      if (!medicine) {
        say("I could not confidently identify that medicine. Please repeat its name.");
        return true;
      }
      changeDraftQuantity(medicine, Number(changeMatch[2]));
      return true;
    }

    const addMatch = value.match(
      /(?:add|include)\s+(.+?)\s+(?:quantity|qty)\s+(\d+)/
    );

    if (addMatch) {
      if (!billActive) {
        say("Please say create bill before adding medicines.");
        return true;
      }

      const medicine = getMedicineFromSpeech(addMatch[1]);

      if (!medicine) {
        say("I could not confidently recognize that medicine. Please say its name again clearly.");
        return true;
      }

      addDraftItem(medicine, Number(addMatch[2]));
      return true;
    }

    // Also accept: "Paracetamol 2 quantity" and "Paracetamol quantity 2".
    const alternateAdd = value.match(
      /^(.+?)\s+(?:(\d+)\s+quantity|quantity\s+(\d+))$/
    );

    if (alternateAdd && billActive) {
      const medicine = getMedicineFromSpeech(alternateAdd[1]);
      const quantity = Number(alternateAdd[2] || alternateAdd[3]);

      if (!medicine) {
        say("I could not confidently recognize that medicine. Please repeat its name.");
        return true;
      }

      addDraftItem(medicine, quantity);
      return true;
    }

    return false;
  }

  function interpretCommand(text) {
    const value = clean(text);

    if (interpretBillingCommand(value)) return;

    if (/\b(expiry|expire|expired|expiring)\b/.test(value)) {
      navigate("expiry");
      say("Opening expiry alerts.");
      return;
    }

    if (/\b(stock|stocks|inventory|available stock)\b/.test(value)) {
      navigate("inventory");
      say("Opening stock management.");
      return;
    }

    if (/\b(dashboard|home|overview|summary)\b/.test(value)) {
      navigate("dashboard");
      say("Opening dashboard.");
      return;
    }

    if (/\b(billing|invoice|sales)\b/.test(value)) {
      navigate("billing");
      say("Opening billing.");
      return;
    }

    if (/\b(search|find|medicine|medicines)\b/.test(value)) {
      const query = value
        .replace(/\b(search|find|show|me|medicine|medicines)\b/g, "")
        .trim();

      setSearch(query);
      setSection("search");
      searchMedicine(query);
      say(query ? `Searching for ${query}.` : "Opening medicine search.");
      return;
    }

    // Do not treat unknown transcripts as medicine or billing commands.
    say("Sorry, I did not understand that command. Please repeat it clearly.");
  }

  function startListening() {
    const SpeechRecognition =
      window.SpeechRecognition || window.webkitSpeechRecognition;

    if (!SpeechRecognition) {
      say("Speech recognition is not supported in this browser. Please use Microsoft Edge or Google Chrome.");
      return;
    }

    if (recognitionRef.current) {
      recognitionRef.current.stop();
    }

    const recognition = new SpeechRecognition();
    recognition.lang = language;
    recognition.continuous = true;
    recognition.interimResults = false;
    recognition.maxAlternatives = 5;

    recognition.onstart = () => {
      setListening(true);
      setMessage("Listening for your command...");
    };

    recognition.onresult = (event) => {
      const result = event.results[event.results.length - 1];

      // Use the best transcript supplied by the browser.
      const transcript = result[0]?.transcript || "";
      setRecognized(transcript);

      if (result.isFinal && transcript.trim()) {
        interpretCommand(transcript);
      }
    };

    recognition.onerror = (event) => {
      setMessage(`Microphone message: ${event.error}. Please try again.`);
    };

    recognition.onend = () => {
      setListening(false);
    };

    recognitionRef.current = recognition;

    try {
      recognition.start();
    } catch {
      setMessage("Could not start the microphone. Please try again.");
    }
  }

  function stopListening() {
    recognitionRef.current?.stop();
    setListening(false);
  }

  async function searchMedicine(query = search) {
    try {
      const result = await request(
        `/api/medicines?q=${encodeURIComponent(query)}`
      );
      setSearchResults(result);
    } catch (error) {
      setMessage(error.message);
    }
  }

  async function findInvoice() {
    if (!invoiceSearch.trim()) {
      say("Please enter an invoice number.");
      return;
    }

    try {
      const result = await request(
        `/api/billing/${encodeURIComponent(invoiceSearch.trim())}`
      );
      setInvoice(result);
      say("Invoice found successfully.");
    } catch (error) {
      setInvoice(null);
      say(error.message);
    }
  }

  const totals = getDraftTotals();

  return (
    <div style={styles.page}>
      <header>
        <h1>🎙️ Welcome to MediVoice AI</h1>
        <p>Manage your pharmacy operations using your voice.</p>
      </header>

      <section style={styles.panel}>
        <h2>Voice Assistant</h2>

        <label>
          Speaking language{" "}
          <select
            style={styles.input}
            value={language}
            onChange={(event) => setLanguage(event.target.value)}
          >
            {languages.map((item) => (
              <option key={item.code} value={item.code}>
                {item.name}
              </option>
            ))}
          </select>
        </label>

        <div style={{ marginTop: 12 }}>
          {!listening ? (
            <button style={styles.button} onClick={startListening}>
              🎤 Start Listening
            </button>
          ) : (
            <button
              style={{ ...styles.button, background: "#dc2626" }}
              onClick={stopListening}
            >
              ⏹ Stop Listening
            </button>
          )}
        </div>

        <p><strong>Microphone:</strong> {listening ? "Active" : "Inactive"}</p>
        <p><strong>Status:</strong> {message}</p>
        <p><strong>Recognized speech:</strong> {recognized || "Waiting for speech..."}</p>
      </section>

      <nav style={{ ...styles.panel, display: "flex", flexWrap: "wrap", gap: 5 }}>
        {[
          ["dashboard", "🏠 Dashboard"],
          ["search", "💊 Medicine Search"],
          ["inventory", "📦 Stock Management"],
          ["expiry", "⏰ Expiry Alerts"],
          ["billing", "🧾 Billing"],
        ].map(([key, label]) => (
          <button
            key={key}
            style={{
              ...styles.button,
              background: section === key ? "#1e40af" : "#64748b",
            }}
            onClick={() => navigate(key)}
          >
            {label}
          </button>
        ))}
      </nav>

      {section === "dashboard" && (
        <section style={styles.panel}>
          <h2>Pharmacy Dashboard</h2>
          <button style={styles.button} onClick={loadDashboard}>Refresh</button>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(150px,1fr))", gap: 12 }}>
            {[
              ["Total Medicines", dashboard.total_medicines],
              ["Available Stock", dashboard.available_stock],
              ["Low Stock", dashboard.low_stock_medicines],
              ["Expiring Batches", dashboard.expiring_batches],
              ["Sales Today", dashboard.sales_today],
            ].map(([label, value]) => (
              <div key={label} style={{ background: "#eff6ff", padding: 16, borderRadius: 9 }}>
                <h3>{label}</h3>
                <strong>{value ?? "—"}</strong>
              </div>
            ))}
          </div>
        </section>
      )}

      {section === "search" && (
        <section style={styles.panel}>
          <h2>Medicine Search</h2>
          <input
            style={styles.input}
            value={search}
            placeholder="Enter medicine name"
            onChange={(event) => setSearch(event.target.value)}
          />
          <button style={styles.button} onClick={() => searchMedicine()}>
            Search
          </button>
          <table style={styles.table}>
            <thead>
              <tr>
                <th style={styles.cell}>Medicine</th>
                <th style={styles.cell}>Brand</th>
                <th style={styles.cell}>Strength</th>
                <th style={styles.cell}>Composition</th>
              </tr>
            </thead>
            <tbody>
              {searchResults.map((item) => (
                <tr key={item.id}>
                  <td style={styles.cell}>{item.medicine_name}</td>
                  <td style={styles.cell}>{item.brand_name}</td>
                  <td style={styles.cell}>{item.strength}</td>
                  <td style={styles.cell}>{item.composition}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {section === "inventory" && (
        <section style={styles.panel}>
          <h2>Stock Management</h2>
          <button style={styles.button} onClick={loadInventory}>Refresh</button>
          <div style={{ overflowX: "auto" }}>
            <table style={styles.table}>
              <thead>
                <tr>
                  {["Medicine ID", "Medicine Name", "Brand Name", "Batch Number", "Quantity Remaining", "MRP", "Expiry Date"].map((heading) => (
                    <th style={styles.cell} key={heading}>{heading}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {inventory.map((item, index) => (
                  <tr key={`${item.medicine_id}-${item.batch_number}-${index}`}>
                    <td style={styles.cell}>{item.medicine_id}</td>
                    <td style={styles.cell}>{item.medicine_name}</td>
                    <td style={styles.cell}>{item.brand_name}</td>
                    <td style={styles.cell}>{item.batch_number}</td>
                    <td style={styles.cell}>{item.quantity_remaining}</td>
                    <td style={styles.cell}>₹{item.mrp}</td>
                    <td style={styles.cell}>{String(item.expiry_date).slice(0, 10)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {section === "expiry" && (
        <section style={styles.panel}>
          <h2>Expiry Alerts</h2>
          <button style={styles.button} onClick={loadExpiry}>Refresh</button>
          <table style={styles.table}>
            <thead>
              <tr>
                {["Medicine", "Brand", "Batch", "Quantity", "Expiry Date", "Alert"].map((heading) => (
                  <th style={styles.cell} key={heading}>{heading}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {expiry.map((item, index) => (
                <tr key={`${item.batch_number}-${index}`}>
                  <td style={styles.cell}>{item.medicine_name}</td>
                  <td style={styles.cell}>{item.brand_name}</td>
                  <td style={styles.cell}>{item.batch_number}</td>
                  <td style={styles.cell}>{item.quantity_remaining}</td>
                  <td style={styles.cell}>{String(item.expiry_date).slice(0, 10)}</td>
                  <td style={styles.cell}>{item.alert}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {section === "billing" && (
        <section style={styles.panel}>
          <h2>Voice Billing</h2>
          <p>
            Start a draft, add medicines by voice, review it, and confirm before
            saving.
          </p>

          <div style={{ background: "#eff6ff", padding: 14, borderRadius: 8 }}>
            <strong>Try saying:</strong>
            <ul>
              <li>Create bill</li>
              <li>Add Paracetamol quantity 2</li>
              <li>Add Cetirizine quantity 1</li>
              <li>Set discount 5 rupees</li>
              <li>Show bill</li>
              <li>Confirm bill</li>
              <li>Cancel bill</li>
            </ul>
          </div>

          <p>
            <strong>Draft status:</strong>{" "}
            {billActive ? "Active — not yet saved" : "No active draft"}
          </p>

          <div style={{ marginTop: 12 }}>
            <button
              style={styles.button}
              onClick={() => {
                setDraft([]);
                setDiscount("0");
                setBillActive(true);
                setInvoice(null);
                say("New draft bill started.");
              }}
            >
              Create Draft Bill
            </button>

            <button style={styles.button} onClick={showDraft}>
              Read Bill
            </button>

            <button
              style={{ ...styles.button, background: "#15803d" }}
              disabled={loading || !billActive || !draft.length}
              onClick={confirmBill}
            >
              {loading ? "Saving..." : "Confirm & Save Bill"}
            </button>

            <button
              style={{ ...styles.button, background: "#dc2626" }}
              onClick={cancelBill}
            >
              Cancel Bill
            </button>
          </div>

          <h3>Draft Bill Items</h3>
          <div style={{ overflowX: "auto" }}>
            <table style={styles.table}>
              <thead>
                <tr>
                  <th style={styles.cell}>Medicine</th>
                  <th style={styles.cell}>Quantity</th>
                  <th style={styles.cell}>Listed MRP</th>
                  <th style={styles.cell}>Estimated Total</th>
                  <th style={styles.cell}>Action</th>
                </tr>
              </thead>
              <tbody>
                {draft.map((item) => (
                  <tr key={item.medicine_id}>
                    <td style={styles.cell}>{item.medicine_name}</td>
                    <td style={styles.cell}>
                      <input
                        style={{ ...styles.input, width: 65 }}
                        type="number"
                        min="1"
                        value={item.quantity}
                        onChange={(event) => {
                          const quantity = Number(event.target.value);
                          if (quantity > 0) {
                            setDraft((previous) =>
                              previous.map((row) =>
                                row.medicine_id === item.medicine_id
                                  ? { ...row, quantity }
                                  : row
                              )
                            );
                          }
                        }}
                      />
                    </td>
                    <td style={styles.cell}>₹{item.unit_price.toFixed(2)}</td>
                    <td style={styles.cell}>₹{(item.quantity * item.unit_price).toFixed(2)}</td>
                    <td style={styles.cell}>
                      <button
                        style={{ ...styles.button, background: "#dc2626" }}
                        onClick={() => {
                          setDraft((previous) =>
                            previous.filter((row) => row.medicine_id !== item.medicine_id)
                          );
                        }}
                      >
                        Remove
                      </button>
                    </td>
                  </tr>
                ))}
                {!draft.length && (
                  <tr><td style={styles.cell} colSpan="5">No medicines added yet.</td></tr>
                )}
              </tbody>
            </table>
          </div>

          <div style={{ marginTop: 16 }}>
            <label>
              Discount in rupees:{" "}
              <input
                style={styles.input}
                type="number"
                min="0"
                value={discount}
                onChange={(event) => setDiscount(event.target.value)}
              />
            </label>
            <h3>Estimated Subtotal: ₹{totals.subtotal.toFixed(2)}</h3>
            <h3>Discount: ₹{totals.discount.toFixed(2)}</h3>
            <h2>Estimated Total: ₹{totals.total.toFixed(2)}</h2>
            <p>
              The backend calculates the final bill using actual available,
              unexpired batches. Its invoice total is authoritative.
            </p>
          </div>

          <hr />

          <h3>Find Existing Invoice</h3>
          <input
            style={styles.input}
            value={invoiceSearch}
            onChange={(event) => setInvoiceSearch(event.target.value)}
            placeholder="Enter invoice number"
          />
          <button style={styles.button} onClick={findInvoice}>
            Find Invoice
          </button>
        </section>
      )}

      {invoice && (
        <section style={styles.panel}>
          <h2>Invoice Details</h2>
          {invoice.invoice_number ? (
            <>
              <p><strong>Invoice:</strong> {invoice.invoice_number}</p>
              <p><strong>Subtotal:</strong> ₹{Number(invoice.subtotal).toFixed(2)}</p>
              <p><strong>Discount:</strong> ₹{Number(invoice.discount).toFixed(2)}</p>
              <h3><strong>Final Amount:</strong> ₹{Number(invoice.final_amount).toFixed(2)}</h3>
              <table style={styles.table}>
                <thead>
                  <tr>
                    <th style={styles.cell}>Medicine ID</th>
                    <th style={styles.cell}>Batch</th>
                    <th style={styles.cell}>Quantity</th>
                    <th style={styles.cell}>Unit Price</th>
                    <th style={styles.cell}>Line Total</th>
                  </tr>
                </thead>
                <tbody>
                  {(invoice.items || []).map((item, index) => (
                    <tr key={index}>
                      <td style={styles.cell}>{item.medicine_id ?? item.medicine_name}</td>
                      <td style={styles.cell}>{item.batch_number}</td>
                      <td style={styles.cell}>{item.quantity}</td>
                      <td style={styles.cell}>₹{Number(item.unit_price ?? item.unit_selling_price).toFixed(2)}</td>
                      <td style={styles.cell}>₹{Number(item.line_total).toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          ) : (
            <>
              <p><strong>Invoice:</strong> {invoice.sale?.invoice_number}</p>
              <p><strong>Subtotal:</strong> ₹{Number(invoice.sale?.total_amount || 0).toFixed(2)}</p>
              <p><strong>Discount:</strong> ₹{Number(invoice.sale?.discount || 0).toFixed(2)}</p>
              <h3>Final Amount: ₹{Number(invoice.sale?.final_amount || 0).toFixed(2)}</h3>
              <table style={styles.table}>
                <thead>
                  <tr>
                    <th style={styles.cell}>Medicine</th>
                    <th style={styles.cell}>Batch</th>
                    <th style={styles.cell}>Quantity</th>
                    <th style={styles.cell}>Unit Price</th>
                    <th style={styles.cell}>Line Total</th>
                  </tr>
                </thead>
                <tbody>
                  {(invoice.items || []).map((item, index) => (
                    <tr key={index}>
                      <td style={styles.cell}>{item.medicine_name}</td>
                      <td style={styles.cell}>{item.batch_number}</td>
                      <td style={styles.cell}>{item.quantity}</td>
                      <td style={styles.cell}>₹{Number(item.unit_selling_price).toFixed(2)}</td>
                      <td style={styles.cell}>₹{Number(item.line_total).toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
          <button style={styles.button} onClick={() => window.print()}>
            Print Invoice
          </button>
        </section>
      )}

      <footer style={{ ...styles.panel, textAlign: "center", color: "#64748b" }}>
        MediVoice AI — Pharmacy operations assistant. Demo data is fictional.
        A pharmacist must verify medicine catalogue information and every bill.
      </footer>
    </div>
  );
}

export default App;
