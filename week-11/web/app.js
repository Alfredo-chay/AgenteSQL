const state = {
  chart: null,
};

const refs = {
  dbType: document.getElementById("dbType"),
  sqliteWrap: document.getElementById("sqliteWrap"),
  postgresWrap: document.getElementById("postgresWrap"),
  sqlitePath: document.getElementById("sqlitePath"),
  postgresUrl: document.getElementById("postgresUrl"),
  askForm: document.getElementById("askForm"),
  question: document.getElementById("question"),
  submitBtn: document.getElementById("submitBtn"),
  feedbackPanel: document.getElementById("feedbackPanel"),
  feedbackText: document.getElementById("feedbackText"),
  answerPanel: document.getElementById("answerPanel"),
  answerText: document.getElementById("answerText"),
  sqlPanel: document.getElementById("sqlPanel"),
  sqlText: document.getElementById("sqlText"),
  tablePanel: document.getElementById("tablePanel"),
  resultTable: document.getElementById("resultTable"),
  chartPanel: document.getElementById("chartPanel"),
  chartTitle: document.getElementById("chartTitle"),
  resultChart: document.getElementById("resultChart"),
  tracePanel: document.getElementById("tracePanel"),
  traceList: document.getElementById("traceList"),
};

function setVisible(element, visible) {
  element.classList.toggle("hidden", !visible);
}

function clearResults() {
  refs.answerText.textContent = "";
  refs.sqlText.textContent = "";
  refs.resultTable.innerHTML = "";
  refs.traceList.innerHTML = "";

  setVisible(refs.answerPanel, false);
  setVisible(refs.sqlPanel, false);
  setVisible(refs.tablePanel, false);
  setVisible(refs.chartPanel, false);
  setVisible(refs.tracePanel, false);
}

function setFeedback(text, visible = true) {
  refs.feedbackText.textContent = text;
  setVisible(refs.feedbackPanel, visible);
}

function updateConnectionFields() {
  const dbType = refs.dbType.value;
  const sqlite = dbType === "sqlite";
  setVisible(refs.sqliteWrap, sqlite);
  setVisible(refs.postgresWrap, !sqlite);
}

function renderTable(rows) {
  refs.resultTable.innerHTML = "";
  if (!Array.isArray(rows) || rows.length === 0) {
    return;
  }

  const columns = Object.keys(rows[0]);
  const thead = document.createElement("thead");
  const headRow = document.createElement("tr");

  for (const col of columns) {
    const th = document.createElement("th");
    th.textContent = col;
    headRow.appendChild(th);
  }

  thead.appendChild(headRow);
  refs.resultTable.appendChild(thead);

  const tbody = document.createElement("tbody");
  for (const row of rows) {
    const tr = document.createElement("tr");
    for (const col of columns) {
      const td = document.createElement("td");
      const value = row[col] === null || row[col] === undefined ? "" : String(row[col]);
      td.textContent = value;
      tr.appendChild(td);
    }
    tbody.appendChild(tr);
  }

  refs.resultTable.appendChild(tbody);
}

function destroyChart() {
  if (state.chart) {
    state.chart.destroy();
    state.chart = null;
  }
}

function renderChart(chartConfig, rows) {
  destroyChart();

  if (!chartConfig || !Array.isArray(rows) || rows.length === 0) {
    setVisible(refs.chartPanel, false);
    return;
  }

  const labels = rows.map((row) => row[chartConfig.xKey]);
  const values = rows.map((row) => row[chartConfig.yKey]);

  refs.chartTitle.textContent = chartConfig.title || "Grafica";
  setVisible(refs.chartPanel, true);

  state.chart = new Chart(refs.resultChart, {
    type: chartConfig.type || "bar",
    data: {
      labels,
      datasets: [
        {
          label: chartConfig.yKey,
          data: values,
          borderWidth: 2,
          backgroundColor: "rgba(11, 97, 176, 0.35)",
          borderColor: "rgba(11, 97, 176, 1)",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: chartConfig.type === "pie" ? {} : {
        y: {
          beginAtZero: true,
        },
      },
    },
  });
}

function renderTrace(trace) {
  refs.traceList.innerHTML = "";
  if (!Array.isArray(trace) || trace.length === 0) {
    setVisible(refs.tracePanel, false);
    return;
  }

  for (const item of trace) {
    const li = document.createElement("li");
    const step = item.step ? String(item.step) : "paso";
    const detail = item.detail ? String(item.detail) : "";
    li.textContent = `${step}: ${detail}`;
    refs.traceList.appendChild(li);
  }

  setVisible(refs.tracePanel, true);
}

async function submitQuestion(event) {
  event.preventDefault();
  clearResults();

  const question = refs.question.value.trim();
  if (!question) {
    setFeedback("Debe escribir una pregunta.");
    return;
  }

  const payload = {
    question,
    connection: {
      dbType: refs.dbType.value,
      sqlitePath: refs.sqlitePath.value.trim(),
      postgresUrl: refs.postgresUrl.value.trim(),
    },
  };

  refs.submitBtn.disabled = true;
  setFeedback("Consultando al agente...");

  try {
    const response = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    const data = await response.json();

    if (data.error) {
      setFeedback(data.error, true);
    } else if (data.warning) {
      setFeedback(data.warning, true);
    } else {
      setFeedback("Consulta completada.", true);
    }

    if (data.answer) {
      refs.answerText.textContent = data.answer;
      setVisible(refs.answerPanel, true);
    }

    if (data.sql) {
      refs.sqlText.textContent = data.sql;
      setVisible(refs.sqlPanel, true);
    }

    if (Array.isArray(data.table) && data.table.length > 0) {
      renderTable(data.table);
      setVisible(refs.tablePanel, true);
    }

    renderChart(data.chart, data.table || []);
    renderTrace(data.trace);
  } catch (error) {
    setFeedback(`Error al consultar backend: ${error}`);
  } finally {
    refs.submitBtn.disabled = false;
  }
}

refs.dbType.addEventListener("change", updateConnectionFields);
refs.askForm.addEventListener("submit", submitQuestion);
updateConnectionFields();
