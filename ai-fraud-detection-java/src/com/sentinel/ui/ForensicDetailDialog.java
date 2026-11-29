package com.sentinel.ui;

import com.sentinel.ml.InferenceStatus;
import com.sentinel.ml.NativeInferenceResponse;
import com.sentinel.model.FeatureAttribution;
import com.sentinel.model.Transaction;
import com.sentinel.service.FraudDetectionEngine;

import javax.swing.*;
import javax.swing.border.EmptyBorder;
import javax.swing.border.LineBorder;
import javax.swing.border.TitledBorder;
import java.awt.*;

/**
 * Dedicated Forensic Investigation Dialog for SENTINEL AI.
 * Displays:
 * 1. Transaction Telemetry Grid
 * 2. Sentinel-Native Machine Learning Advisory (Anomaly Score, Latency, Model ID, Status)
 * 3. AI Ensemble Feature Attributions (SHAP Signals from rule detectors)
 * 4. Analyst Investigation Notes & Manual Resolution Actions
 *
 * Strict Guardrail:
 * Rule-based decision from CompositeEnsembleDetector is authoritative.
 * ML Advisory is strictly non-authoritative and can never independently alter decisions.
 */
public class ForensicDetailDialog extends JDialog {

    private static final Color BG_DARK = new Color(15, 23, 42);       // #0F172A
    private static final Color SURFACE = new Color(30, 41, 59);       // #1E293B
    private static final Color SURFACE_LIGHT = new Color(51, 65, 85); // #334155
    private static final Color BORDER = new Color(71, 85, 105);       // #475569
    private static final Color TEXT_MAIN = new Color(248, 250, 252);  // #F8FAFC
    private static final Color TEXT_MUTED = new Color(148, 163, 184); // #94A3B8
    private static final Color ACCENT = new Color(56, 189, 248);      // #38BDF8
    private static final Color COLOR_GREEN = new Color(34, 197, 94);  // #22C55E
    private static final Color COLOR_AMBER = new Color(245, 158, 11); // #F59E0B
    private static final Color COLOR_ROSE = new Color(244, 63, 94);   // #F43F5E
    private static final Color COLOR_PURPLE = new Color(168, 85, 247);// #A855F7

    private final Transaction tx;
    private final FraudDetectionEngine engine;
    private final String role;
    private final String sessionUser;
    private final Runnable onResolutionCallback;

    public ForensicDetailDialog(Frame owner, Transaction tx, FraudDetectionEngine engine,
                                String role, String sessionUser, Runnable onResolutionCallback) {
        super(owner, "Sentinel Forensic Investigation — " + (tx != null ? tx.getTransactionId() : "Unknown"), true);
        this.tx = tx;
        this.engine = engine;
        this.role = role;
        this.sessionUser = sessionUser;
        this.onResolutionCallback = onResolutionCallback;

        initComponents();
    }

    private void initComponents() {
        setSize(780, 820);
        setMinimumSize(new Dimension(700, 720));
        setLocationRelativeTo(getOwner());
        getContentPane().setBackground(BG_DARK);

        JPanel panel = new JPanel(new BorderLayout(0, 14));
        panel.setBackground(BG_DARK);
        panel.setBorder(new EmptyBorder(16, 20, 16, 20));

        // 1. Header Panel
        JPanel headerPanel = new JPanel(new BorderLayout());
        headerPanel.setOpaque(false);
        JLabel header = new JLabel("Forensic Analysis — " + (tx != null ? tx.getTransactionId() : ""));
        header.setFont(new Font("SansSerif", Font.BOLD, 16));
        header.setForeground(ACCENT);

        String currentStatus = (tx != null && tx.getAnalystStatus() != null) ? tx.getAnalystStatus() : "PENDING";
        Color badgeColor = "APPROVED_OVERRIDE".equals(currentStatus) ? COLOR_GREEN :
                ("CONFIRMED_FRAUD".equals(currentStatus) ? COLOR_ROSE : COLOR_AMBER);
        JLabel statusBadge = createPillBadge("STATUS: " + currentStatus, badgeColor);

        headerPanel.add(header, BorderLayout.WEST);
        headerPanel.add(statusBadge, BorderLayout.EAST);
        panel.add(headerPanel, BorderLayout.NORTH);

        // Center Content Scroll
        JPanel centerContent = new JPanel();
        centerContent.setLayout(new BoxLayout(centerContent, BoxLayout.Y_AXIS));
        centerContent.setBackground(BG_DARK);
        centerContent.setOpaque(true);

        // 2. Transaction Telemetry Grid
        centerContent.add(createTelemetryPanel());
        centerContent.add(Box.createVerticalStrut(12));

        // 3. Machine Learning Advisory Panel (Phase 25 UI Requirement)
        centerContent.add(createMLAdvisoryPanel());
        centerContent.add(Box.createVerticalStrut(12));

        // 4. Rule Ensemble Feature Attributions (SHAP Signals)
        centerContent.add(createAttributionsPanel());
        centerContent.add(Box.createVerticalStrut(12));

        // 5. Analyst Notes Field
        JTextField txtNotes = new JTextField("Analyst verified order details against cardholder profile.", 35);
        styleTextField(txtNotes);
        JPanel notesPanel = new JPanel(new BorderLayout(0, 4));
        notesPanel.setBackground(SURFACE);
        notesPanel.setOpaque(true);
        notesPanel.setBorder(BorderFactory.createCompoundBorder(
                BorderFactory.createTitledBorder(new LineBorder(BORDER, 1), "Analyst Investigation Rationale & Notes (Max 500 chars)",
                        TitledBorder.LEFT, TitledBorder.TOP, new Font("SansSerif", Font.BOLD, 11), ACCENT),
                new EmptyBorder(8, 12, 10, 12)
        ));
        notesPanel.add(txtNotes, BorderLayout.CENTER);
        centerContent.add(notesPanel);

        JScrollPane mainScroll = new JScrollPane(centerContent);
        mainScroll.getViewport().setBackground(BG_DARK);
        mainScroll.setBackground(BG_DARK);
        mainScroll.setBorder(null);
        mainScroll.setHorizontalScrollBarPolicy(ScrollPaneConstants.HORIZONTAL_SCROLLBAR_NEVER);
        mainScroll.getVerticalScrollBar().setUnitIncrement(16);
        panel.add(mainScroll, BorderLayout.CENTER);

        // 6. Action Buttons Panel
        JPanel actionPanel = new JPanel(new FlowLayout(FlowLayout.RIGHT, 8, 0));
        actionPanel.setOpaque(false);

        JButton btnClose = createStyledButton("Keep Pending / Close", SURFACE_LIGHT, TEXT_MAIN);
        btnClose.addActionListener(e -> dispose());
        actionPanel.add(btnClose);

        JButton btnApprove = createStyledButton("✅ Mark Legitimate (Approve Override)", COLOR_GREEN, Color.WHITE);
        btnApprove.addActionListener(e -> handleApprove(txtNotes.getText().trim()));
        actionPanel.add(btnApprove);

        JButton btnBlacklist = createStyledButton("🚨 Confirm Fraud & Blacklist", COLOR_ROSE, Color.WHITE);
        btnBlacklist.addActionListener(e -> handleBlacklist(txtNotes.getText().trim()));
        actionPanel.add(btnBlacklist);

        panel.add(actionPanel, BorderLayout.SOUTH);
        setContentPane(panel);
    }

    private JPanel createTelemetryPanel() {
        JPanel details = new JPanel(new GridLayout(0, 2, 10, 6));
        details.setBackground(SURFACE);
        details.setOpaque(true);
        details.setBorder(BorderFactory.createCompoundBorder(
                BorderFactory.createTitledBorder(new LineBorder(BORDER, 1), "Core Transaction Telemetry",
                        TitledBorder.LEFT, TitledBorder.TOP, new Font("SansSerif", Font.BOLD, 11), ACCENT),
                new EmptyBorder(10, 14, 12, 14)
        ));

        if (tx == null) return details;

        String[][] rows = {
                {"Customer Name", tx.getUserFullName()},
                {"User Entity ID", tx.getUserId()},
                {"Card Masked", tx.getCardMasked()},
                {"Issuing Bank", tx.getBank()},
                {"Amount", String.format("$%.2f %s", tx.getAmount(), tx.getCurrency())},
                {"Location", tx.getLocation()},
                {"IP Address", tx.getIpAddress()},
                {"VPN / Tor Route", tx.isVpnOrTor() ? "YES (Tor / Datacenter Proxy Detected)" : "No (Direct Residential)"},
                {"Authoritative Rule Score", tx.getResult() != null ? tx.getResult().getRiskScore() + " / 100" : "Unscored"},
                {"Rule Engine Verdict", tx.getResult() != null ? tx.getResult().getVerdict().name() : "PENDING"},
                {"Primary Rule Signal", tx.getResult() != null ? tx.getResult().getDominantThreat() : "None"}
        };

        for (String[] r : rows) {
            JLabel k = new JLabel(r[0] + ":");
            k.setForeground(TEXT_MUTED);
            k.setFont(new Font("SansSerif", Font.BOLD, 11));
            JLabel v = new JLabel(r[1] != null ? r[1] : "");
            v.setForeground(TEXT_MAIN);
            v.setFont(new Font("Monospaced", Font.PLAIN, 11));
            details.add(k);
            details.add(v);
        }
        return details;
    }

    /**
     * Creates the Native ML Advisory card displaying anomaly score, model ID, latency, and status.
     * Clearly distinguishes authoritative rule decision vs advisory ML signal.
     */
    private JPanel createMLAdvisoryPanel() {
        JPanel mlCard = new JPanel(new BorderLayout(0, 8));
        mlCard.setBackground(SURFACE);
        mlCard.setOpaque(true);
        mlCard.setBorder(BorderFactory.createCompoundBorder(
                BorderFactory.createTitledBorder(new LineBorder(COLOR_PURPLE, 1),
                        "🤖 Sentinel Native Machine Learning Advisory (Python Localhost Microservice)",
                        TitledBorder.LEFT, TitledBorder.TOP, new Font("SansSerif", Font.BOLD, 11), COLOR_PURPLE),
                new EmptyBorder(10, 14, 12, 14)
        ));

        NativeInferenceResponse mlResp = tx != null ? tx.getMlResponse() : null;

        JPanel grid = new JPanel(new GridLayout(0, 2, 10, 6));
        grid.setOpaque(false);

        if (mlResp != null && mlResp.getStatus() == InferenceStatus.SUCCESS) {
            double score = mlResp.getFraudRiskScore() != null ? mlResp.getFraudRiskScore() : 0.0;
            String scorePercent = String.format("%.1f%%", score * 100.0);
            String rawScoreStr = String.format("%.4f", score);

            String anomalyLevel;
            Color levelColor;
            if (score >= 0.70) {
                anomalyLevel = "HIGH ANOMALY (Extreme Distributional Outlier)";
                levelColor = COLOR_ROSE;
            } else if (score >= 0.40) {
                anomalyLevel = "ELEVATED (Notable Deviation from Empirical Normal)";
                levelColor = COLOR_AMBER;
            } else {
                anomalyLevel = "NORMAL (Conforms to Standard Baseline)";
                levelColor = COLOR_GREEN;
            }

            addDetailRow(grid, "ML Service Status:", "CONNECTED (HTTP 200 OK)", COLOR_GREEN);
            addDetailRow(grid, "Active Model:", mlResp.getModelId() + " (v" + mlResp.getModelVersion() + ")", TEXT_MAIN);
            addDetailRow(grid, "Advisory Anomaly Score:", rawScoreStr + " (" + scorePercent + ")", levelColor);
            addDetailRow(grid, "Anomaly Classification:", anomalyLevel, levelColor);
            addDetailRow(grid, "Inference Latency:", String.format("%.2f ms", mlResp.getLatencyMs()), TEXT_MAIN);
            addDetailRow(grid, "Decision Authority:", "ADVISORY ONLY (Rule Engine is Sole Decision Authority)", TEXT_MUTED);

        } else if (mlResp != null && mlResp.getStatus() == InferenceStatus.DISABLED) {
            addDetailRow(grid, "ML Service Status:", "DISABLED (Adapter inactive)", TEXT_MUTED);
            addDetailRow(grid, "Advisory Score:", "None (Withheld per contract safety)", TEXT_MUTED);
            addDetailRow(grid, "Decision Authority:", "CompositeEnsembleDetector retains 100% authority", TEXT_MAIN);

        } else if (mlResp != null && mlResp.getStatus() == InferenceStatus.TIMEOUT) {
            addDetailRow(grid, "ML Service Status:", "TIMEOUT (>50ms bounded limit exceeded)", COLOR_AMBER);
            addDetailRow(grid, "Advisory Score:", "None (Omitted to prevent lag)", TEXT_MUTED);
            addDetailRow(grid, "Fail-Safe Mechanism:", "Active (Live transaction processing unperturbed)", COLOR_GREEN);

        } else {
            // Service offline or uncalled
            String errorDetail = (mlResp != null && mlResp.getErrorMessage() != null)
                    ? mlResp.getErrorMessage()
                    : "Python service offline at 127.0.0.1:8000";
            addDetailRow(grid, "ML Service Status:", "OFFLINE / UNAVAILABLE", COLOR_AMBER);
            addDetailRow(grid, "Advisory Score:", "None (Score strictly omitted on failure)", TEXT_MUTED);
            addDetailRow(grid, "Connection Diagnostics:", errorDetail, TEXT_MUTED);
            addDetailRow(grid, "System Protection:", "Fail-Safe Active (Zero impact on rule decision)", COLOR_GREEN);
        }

        mlCard.add(grid, BorderLayout.CENTER);

        // Explanatory footer note
        JLabel lblNotice = new JLabel("<html><body style='width: 600px; color: #94A3B8; font-size: 10px;'>"
                + "Notice: The ML Anomaly Score is an advisory signal computed by evaluating the 9 Sentinel-Native features "
                + "against baseline normal traffic distributions. It does NOT independently approve, challenge, or block transactions.</body></html>");
        lblNotice.setBorder(new EmptyBorder(6, 0, 0, 0));
        mlCard.add(lblNotice, BorderLayout.SOUTH);

        return mlCard;
    }

    private void addDetailRow(JPanel grid, String label, String value, Color valueColor) {
        JLabel k = new JLabel(label);
        k.setForeground(TEXT_MUTED);
        k.setFont(new Font("SansSerif", Font.BOLD, 11));
        JLabel v = new JLabel(value);
        v.setForeground(valueColor);
        v.setFont(new Font("Monospaced", Font.BOLD, 11));
        grid.add(k);
        grid.add(v);
    }

    private JPanel createAttributionsPanel() {
        JPanel xaiPanel = new JPanel(new BorderLayout(0, 6));
        xaiPanel.setBackground(SURFACE);
        xaiPanel.setOpaque(true);
        xaiPanel.setBorder(BorderFactory.createCompoundBorder(
                BorderFactory.createTitledBorder(new LineBorder(BORDER, 1), "AI Ensemble Feature Attributions (SHAP Signals)",
                        TitledBorder.LEFT, TitledBorder.TOP, new Font("SansSerif", Font.BOLD, 11), ACCENT),
                new EmptyBorder(8, 12, 10, 12)
        ));

        JPanel listPanel = new JPanel();
        listPanel.setLayout(new BoxLayout(listPanel, BoxLayout.Y_AXIS));
        listPanel.setBackground(SURFACE);
        listPanel.setOpaque(true);

        if (tx != null && tx.getResult() != null && tx.getResult().getAttributions() != null && !tx.getResult().getAttributions().isEmpty()) {
            for (FeatureAttribution fa : tx.getResult().getAttributions()) {
                JPanel card = new JPanel(new BorderLayout(8, 4));
                card.setBackground(SURFACE_LIGHT);
                card.setBorder(BorderFactory.createCompoundBorder(
                        new LineBorder(BORDER, 1, true),
                        new EmptyBorder(6, 10, 6, 10)
                ));

                JPanel top = new JPanel(new BorderLayout());
                top.setOpaque(false);
                JLabel lblName = new JLabel(fa.getFeatureName());
                lblName.setFont(new Font("Monospaced", Font.BOLD, 12));
                lblName.setForeground(TEXT_MAIN);

                String sign = fa.getImpactPoints() >= 0 ? "+" : "";
                JLabel lblPts = new JLabel(String.format("%s%.1f pts", sign, fa.getImpactPoints()));
                lblPts.setFont(new Font("Monospaced", Font.BOLD, 12));
                lblPts.setForeground(fa.isRiskIncreasing() ? COLOR_ROSE : COLOR_GREEN);

                top.add(lblName, BorderLayout.WEST);
                top.add(lblPts, BorderLayout.EAST);
                card.add(top, BorderLayout.NORTH);

                if (fa.getDescription() != null && !fa.getDescription().trim().isEmpty()) {
                    JTextArea desc = new JTextArea(fa.getDescription().trim());
                    desc.setWrapStyleWord(true);
                    desc.setLineWrap(true);
                    desc.setEditable(false);
                    desc.setFocusable(false);
                    desc.setBackground(SURFACE_LIGHT);
                    desc.setForeground(TEXT_MUTED);
                    desc.setFont(new Font("SansSerif", Font.PLAIN, 11));
                    card.add(desc, BorderLayout.CENTER);
                }

                listPanel.add(card);
                listPanel.add(Box.createVerticalStrut(6));
            }
        } else {
            JTextArea emptyDesc = new JTextArea("No individual feature attributions recorded for this transaction.");
            emptyDesc.setEditable(false);
            emptyDesc.setBackground(SURFACE);
            emptyDesc.setForeground(TEXT_MUTED);
            emptyDesc.setFont(new Font("SansSerif", Font.ITALIC, 11));
            listPanel.add(emptyDesc);
        }

        JScrollPane scroll = new JScrollPane(listPanel);
        scroll.getViewport().setBackground(SURFACE);
        scroll.setBackground(SURFACE);
        scroll.setBorder(new LineBorder(BORDER, 1));
        scroll.setPreferredSize(new Dimension(580, 140));
        xaiPanel.add(scroll, BorderLayout.CENTER);
        return xaiPanel;
    }

    private void handleApprove(String notes) {
        if (!LoginDialog.ROLE_ADMIN.equals(role)) {
            JOptionPane.showMessageDialog(this, "Unauthorized: Requires Administrator privileges.", "Error", JOptionPane.ERROR_MESSAGE);
            return;
        }
        try {
            engine.getTransactionDAO().updateAnalystStatus(tx.getTransactionId(), "APPROVED_OVERRIDE");
            engine.getAuditLogDAO().insertAuditLog(tx.getTransactionId(), sessionUser, "APPROVED_OVERRIDE", notes, System.currentTimeMillis());
            tx.setAnalystStatus("APPROVED_OVERRIDE");
            JOptionPane.showMessageDialog(this, "Transaction marked legitimate via Manual Override.\nAudit log recorded.", "Outcome Saved", JOptionPane.INFORMATION_MESSAGE);
            dispose();
            if (onResolutionCallback != null) onResolutionCallback.run();
        } catch (Exception ex) {
            JOptionPane.showMessageDialog(this, "Database Error: " + ex.getMessage(), "Error", JOptionPane.ERROR_MESSAGE);
        }
    }

    private void handleBlacklist(String notes) {
        if (!LoginDialog.ROLE_ADMIN.equals(role)) {
            JOptionPane.showMessageDialog(this, "Unauthorized: Requires Administrator privileges.", "Error", JOptionPane.ERROR_MESSAGE);
            return;
        }
        try {
            engine.getTransactionDAO().updateAnalystStatus(tx.getTransactionId(), "CONFIRMED_FRAUD");
            engine.getAuditLogDAO().insertAuditLog(tx.getTransactionId(), sessionUser, "CONFIRMED_FRAUD", notes, System.currentTimeMillis());
            tx.setAnalystStatus("CONFIRMED_FRAUD");
            JOptionPane.showMessageDialog(this, "Transaction confirmed as fraudulent.\nAudit log recorded.", "Outcome Saved", JOptionPane.INFORMATION_MESSAGE);
            dispose();
            if (onResolutionCallback != null) onResolutionCallback.run();
        } catch (Exception ex) {
            JOptionPane.showMessageDialog(this, "Database Error: " + ex.getMessage(), "Error", JOptionPane.ERROR_MESSAGE);
        }
    }

    private JLabel createPillBadge(String text, Color color) {
        JLabel l = new JLabel(text);
        l.setFont(new Font("SansSerif", Font.BOLD, 11));
        l.setForeground(color);
        l.setBorder(BorderFactory.createCompoundBorder(
                new LineBorder(color, 1, true),
                new EmptyBorder(3, 8, 3, 8)
        ));
        return l;
    }

    private void styleTextField(JTextField f) {
        f.setBackground(SURFACE_LIGHT);
        f.setForeground(TEXT_MAIN);
        f.setCaretColor(ACCENT);
        f.setFont(new Font("SansSerif", Font.PLAIN, 12));
        f.setBorder(BorderFactory.createCompoundBorder(
                new LineBorder(BORDER, 1),
                new EmptyBorder(6, 10, 6, 10)
        ));
    }

    private JButton createStyledButton(String text, Color bg, Color fg) {
        JButton b = new JButton(text);
        b.setFont(new Font("SansSerif", Font.BOLD, 12));
        b.setBackground(bg);
        b.setForeground(fg);
        b.setFocusPainted(false);
        b.setBorder(new EmptyBorder(8, 14, 8, 14));
        b.setCursor(new Cursor(Cursor.HAND_CURSOR));
        return b;
    }
}
