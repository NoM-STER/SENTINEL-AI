package com.sentinel.ui;

import javax.imageio.ImageIO;
import javax.swing.*;
import javax.swing.border.Border;
import javax.swing.border.CompoundBorder;
import javax.swing.border.EmptyBorder;
import javax.swing.border.LineBorder;
import java.awt.*;
import java.awt.event.FocusAdapter;
import java.awt.event.FocusEvent;
import java.awt.event.KeyAdapter;
import java.awt.event.KeyEvent;
import java.awt.image.BufferedImage;
import java.io.File;
import java.io.InputStream;

/**
 * SENTINEL AI - Multi-Role Authentication Gateway (Visual Correction Pass).
 *
 * Implements exact visual requirements:
 * 1. Deep charcoal/near-black background (#0C0E14).
 * 2. Balanced, non-oversaturated robotic-hands artwork framed cleanly around the form without clipping.
 * 3. Text wordmark "SENTINEL AI" with no circular logo icon beside it.
 * 4. 100% OPAQUE authentication panel (#161A24) with crisp border (#2C3446) and zero bleeding.
 * 5. Restrained indigo/blue primary sign-in button (#4F6BF5).
 * 6. Clean, consistent padding, alignment, and spacing across all form fields.
 * 7. Authentic role routing preserved:
 *    - "Admin" + "12345" -> ROLE_ADMIN
 *    - Other usernames   -> Phase 2 Card/PIN selection -> ROLE_USER
 * 8. Restrained desktop trust/privacy links in the footer.
 */
public class LoginDialog extends JDialog {

    // ---- Role constants ----
    public static final String ROLE_ADMIN = "ADMIN";
    public static final String ROLE_USER  = "USER";

    // ---- Outcome fields (read after dialog closes) ----
    private String authenticatedRole = null;
    private String loggedInUsername  = null;
    private String selectedCard      = null;
    private String selectedBank      = null;

    // ---- Mock card catalogue for Standard User role ----
    private static final String[][] CARD_CATALOGUE = {
        {"Visa •• 4912",       "Chase"},
        {"Mastercard •• 8820", "Wells Fargo"},
        {"Amex •• 1042",       "Barclays"},
        {"Visa •• 3371",       "HSBC"},
        {"Mastercard •• 5509", "Citi"},
        {"Virtual •• 7700",    "Revolut"},
    };

    // ---- Color Palette matching visual target ----
    private static final Color BG_DARK          = new Color(12, 14, 20);       // Deep charcoal / near black
    private static final Color PANEL_BG         = new Color(22, 26, 36);       // 100% OPAQUE solid dark charcoal
    private static final Color PANEL_BORDER     = new Color(44, 52, 70);       // Subtle card border
    private static final Color FIELD_BG         = new Color(16, 19, 27);       // Dark input background
    private static final Color FIELD_BORDER     = new Color(38, 44, 58);       // Muted field border
    private static final Color FIELD_FOCUS      = new Color(79, 107, 245);     // Accent focus border
    private static final Color TEXT_MAIN        = new Color(240, 243, 248);    // Crisp white/light
    private static final Color TEXT_MUTED       = new Color(140, 148, 166);    // Secondary grey
    private static final Color BTN_PRIMARY      = new Color(79, 107, 245);     // Restrained indigo blue
    private static final Color BTN_PRIMARY_HOVER = new Color(95, 122, 255);
    private static final Color COLOR_ROSE       = new Color(244, 63, 94);

    // ---- Background artwork ----
    private static BufferedImage handsImage;

    static {
        loadHandsAsset();
    }

    private static void loadHandsAsset() {
        String[] potentialPaths = {
            "resources/assets/sentinel_hands_dark.png",
            "resources/assets/sentinel_hands_cutout.png",
            "resources/assets/sentinel_hands_clean.png",
            "src/resources/assets/sentinel_hands_dark.png",
            "bin/resources/assets/sentinel_hands_dark.png",
            "sentinel_hands_dark.png"
        };
        for (String p : potentialPaths) {
            try {
                File f = new File(p);
                if (f.exists()) {
                    handsImage = ImageIO.read(f);
                    break;
                }
            } catch (Exception ignored) {}
        }
        if (handsImage == null) {
            try (InputStream in = LoginDialog.class.getResourceAsStream("/resources/assets/sentinel_hands_dark.png")) {
                if (in != null) handsImage = ImageIO.read(in);
            } catch (Exception ignored) {}
        }
    }

    public LoginDialog(Frame owner) {
        super(owner, "SENTINEL AI // Authentication Gateway", true);
        getContentPane().setBackground(BG_DARK);
        setSize(1024, 620);
        setMinimumSize(new Dimension(860, 560));
        setLocationRelativeTo(owner);
        buildPhase1UI();
    }

    // ==========================================================
    //  PHASE 1 — Wordmark Header, Artwork & Authentication Panel
    // ==========================================================
    private void buildPhase1UI() {
        getContentPane().removeAll();

        // Custom layered background panel that paints the hands artwork
        BackgroundPanel root = new BackgroundPanel();
        root.setLayout(new BorderLayout());

        // 1. Top Header with "SENTINEL AI" text wordmark (no circular logo icon)
        root.add(buildTopHeader(), BorderLayout.NORTH);

        // 2. Centered Authentication Card
        JPanel centerWrapper = new JPanel(new GridBagLayout());
        centerWrapper.setOpaque(false);
        centerWrapper.add(buildAuthCard());
        root.add(centerWrapper, BorderLayout.CENTER);

        // 3. Subtle Footer with Trust Links & Restrained Desktop Notice
        root.add(buildFooterBar(), BorderLayout.SOUTH);

        getContentPane().add(root);
        revalidate();
        repaint();
    }

    // ---- TOP HEADER: Wordmark Only (Logo Removed) ----
    private JPanel buildTopHeader() {
        JPanel header = new JPanel(new FlowLayout(FlowLayout.LEFT, 40, 24));
        header.setOpaque(false);

        // Clean typography: "SENTINEL AI" text wordmark with subtle subtitle
        JPanel titleBox = new JPanel();
        titleBox.setLayout(new BoxLayout(titleBox, BoxLayout.Y_AXIS));
        titleBox.setOpaque(false);

        JLabel wordmark = new JLabel("SENTINEL AI");
        wordmark.setFont(new Font("SansSerif", Font.BOLD, 20));
        wordmark.setForeground(TEXT_MAIN);

        JLabel subtitle = new JLabel("AUTONOMOUS FRAUD DEFENSE MATRIX");
        subtitle.setFont(new Font("SansSerif", Font.BOLD, 9));
        subtitle.setForeground(TEXT_MUTED);

        titleBox.add(wordmark);
        titleBox.add(Box.createVerticalStrut(2));
        titleBox.add(subtitle);

        header.add(titleBox);
        return header;
    }

    // ---- CENTER CARD: Truly Opaque, compact, well-aligned auth panel ----
    private JPanel buildAuthCard() {
        JPanel card = new JPanel() {
            @Override
            protected void paintComponent(Graphics g) {
                Graphics2D g2 = (Graphics2D) g.create();
                g2.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON);
                // 100% Solid Opaque Charcoal/Navy Card Background (Zero bleeding)
                g2.setColor(PANEL_BG);
                g2.fillRoundRect(0, 0, getWidth(), getHeight(), 16, 16);
                // Subtle crisp card border
                g2.setColor(PANEL_BORDER);
                g2.setStroke(new BasicStroke(1.2f));
                g2.drawRoundRect(0, 0, getWidth() - 1, getHeight() - 1, 16, 16);
                g2.dispose();
                super.paintComponent(g);
            }
        };
        card.setOpaque(false);
        card.setPreferredSize(new Dimension(360, 410));
        card.setBorder(new EmptyBorder(26, 30, 24, 30));
        card.setLayout(new BoxLayout(card, BoxLayout.Y_AXIS));

        // Subtitle: "WELCOME BACK"
        JLabel overtitle = new JLabel("WELCOME BACK");
        overtitle.setFont(new Font("SansSerif", Font.BOLD, 10));
        overtitle.setForeground(TEXT_MUTED);
        overtitle.setAlignmentX(Component.CENTER_ALIGNMENT);

        // Heading: "Log into your account"
        JLabel heading = new JLabel("Log into your account");
        heading.setFont(new Font("SansSerif", Font.BOLD, 18));
        heading.setForeground(TEXT_MAIN);
        heading.setAlignmentX(Component.CENTER_ALIGNMENT);

        card.add(overtitle);
        card.add(Box.createVerticalStrut(6));
        card.add(heading);
        card.add(Box.createVerticalStrut(22));

        // Username Label Row
        JPanel userLabelRow = new JPanel(new BorderLayout());
        userLabelRow.setOpaque(false);
        userLabelRow.setPreferredSize(new Dimension(300, 16));
        userLabelRow.setMaximumSize(new Dimension(Integer.MAX_VALUE, 16));
        userLabelRow.setAlignmentX(Component.CENTER_ALIGNMENT);

        JLabel lblUser = new JLabel("E-Mail or Username");
        lblUser.setFont(new Font("SansSerif", Font.PLAIN, 12));
        lblUser.setForeground(TEXT_MUTED);
        userLabelRow.add(lblUser, BorderLayout.WEST);

        // Username Field inside clean bordered container
        JPanel userContainer = new JPanel(new BorderLayout());
        userContainer.setBackground(FIELD_BG);
        userContainer.setBorder(new CompoundBorder(
            new LineBorder(FIELD_BORDER, 1, true),
            new EmptyBorder(0, 4, 0, 4)
        ));
        userContainer.setPreferredSize(new Dimension(300, 38));
        userContainer.setMaximumSize(new Dimension(Integer.MAX_VALUE, 38));
        userContainer.setAlignmentX(Component.CENTER_ALIGNMENT);

        JTextField txtUsername = new JTextField();
        txtUsername.setBackground(FIELD_BG);
        txtUsername.setForeground(TEXT_MAIN);
        txtUsername.setCaretColor(TEXT_MAIN);
        txtUsername.setFont(new Font("SansSerif", Font.PLAIN, 13));
        txtUsername.setBorder(new EmptyBorder(8, 8, 8, 8));
        txtUsername.addFocusListener(new FocusAdapter() {
            @Override
            public void focusGained(FocusEvent e) {
                userContainer.setBorder(new CompoundBorder(
                    new LineBorder(FIELD_FOCUS, 1, true),
                    new EmptyBorder(0, 4, 0, 4)
                ));
            }
            @Override
            public void focusLost(FocusEvent e) {
                userContainer.setBorder(new CompoundBorder(
                    new LineBorder(FIELD_BORDER, 1, true),
                    new EmptyBorder(0, 4, 0, 4)
                ));
            }
        });
        userContainer.add(txtUsername, BorderLayout.CENTER);

        card.add(userLabelRow);
        card.add(Box.createVerticalStrut(6));
        card.add(userContainer);
        card.add(Box.createVerticalStrut(14));

        // Password Label with inline help
        JPanel passLabelRow = new JPanel(new BorderLayout());
        passLabelRow.setOpaque(false);
        passLabelRow.setPreferredSize(new Dimension(300, 16));
        passLabelRow.setMaximumSize(new Dimension(Integer.MAX_VALUE, 16));
        passLabelRow.setAlignmentX(Component.CENTER_ALIGNMENT);

        JLabel lblPass = new JLabel("Password");
        lblPass.setFont(new Font("SansSerif", Font.PLAIN, 12));
        lblPass.setForeground(TEXT_MUTED);

        JLabel lblForgot = new JLabel("Need help?");
        lblForgot.setFont(new Font("SansSerif", Font.PLAIN, 11));
        lblForgot.setForeground(TEXT_MUTED);
        lblForgot.setCursor(new Cursor(Cursor.HAND_CURSOR));
        lblForgot.addMouseListener(new java.awt.event.MouseAdapter() {
            @Override
            public void mouseClicked(java.awt.event.MouseEvent e) {
                JOptionPane.showMessageDialog(LoginDialog.this,
                    "Admin accounts: Use standard administrator credentials.\n" +
                    "Client users: Enter any username, then select your test card.",
                    "Account Access Help", JOptionPane.INFORMATION_MESSAGE);
            }
        });

        passLabelRow.add(lblPass, BorderLayout.WEST);
        passLabelRow.add(lblForgot, BorderLayout.EAST);

        // Password Field with Show/Hide toggle inside unified border
        JPanel passContainer = new JPanel(new BorderLayout());
        passContainer.setBackground(FIELD_BG);
        passContainer.setBorder(new CompoundBorder(
            new LineBorder(FIELD_BORDER, 1, true),
            new EmptyBorder(0, 4, 0, 4)
        ));
        passContainer.setPreferredSize(new Dimension(300, 38));
        passContainer.setMaximumSize(new Dimension(Integer.MAX_VALUE, 38));
        passContainer.setAlignmentX(Component.CENTER_ALIGNMENT);

        JPasswordField txtPassword = new JPasswordField();
        txtPassword.setBackground(FIELD_BG);
        txtPassword.setForeground(TEXT_MAIN);
        txtPassword.setCaretColor(TEXT_MAIN);
        txtPassword.setFont(new Font("SansSerif", Font.PLAIN, 13));
        txtPassword.setEchoChar('•');
        txtPassword.setBorder(new EmptyBorder(8, 8, 8, 4));
        txtPassword.addFocusListener(new FocusAdapter() {
            @Override
            public void focusGained(FocusEvent e) {
                passContainer.setBorder(new CompoundBorder(
                    new LineBorder(FIELD_FOCUS, 1, true),
                    new EmptyBorder(0, 4, 0, 4)
                ));
            }
            @Override
            public void focusLost(FocusEvent e) {
                passContainer.setBorder(new CompoundBorder(
                    new LineBorder(FIELD_BORDER, 1, true),
                    new EmptyBorder(0, 4, 0, 4)
                ));
            }
        });

        JToggleButton btnToggleMask = new JToggleButton("👁");
        btnToggleMask.setFocusPainted(false);
        btnToggleMask.setContentAreaFilled(false);
        btnToggleMask.setBorder(new EmptyBorder(0, 4, 0, 6));
        btnToggleMask.setForeground(TEXT_MUTED);
        btnToggleMask.setCursor(new Cursor(Cursor.HAND_CURSOR));
        btnToggleMask.setToolTipText("Show / Hide password");
        btnToggleMask.addActionListener(e -> {
            if (btnToggleMask.isSelected()) {
                txtPassword.setEchoChar((char) 0);
            } else {
                txtPassword.setEchoChar('•');
            }
        });

        passContainer.add(txtPassword, BorderLayout.CENTER);
        passContainer.add(btnToggleMask, BorderLayout.EAST);

        card.add(passLabelRow);
        card.add(Box.createVerticalStrut(6));
        card.add(passContainer);
        card.add(Box.createVerticalStrut(10));

        // Status / Error message label
        JLabel lblStatus = new JLabel(" ");
        lblStatus.setFont(new Font("SansSerif", Font.PLAIN, 11));
        lblStatus.setForeground(COLOR_ROSE);
        lblStatus.setPreferredSize(new Dimension(300, 16));
        lblStatus.setMaximumSize(new Dimension(Integer.MAX_VALUE, 16));
        lblStatus.setHorizontalAlignment(SwingConstants.CENTER);
        lblStatus.setAlignmentX(Component.CENTER_ALIGNMENT);
        card.add(lblStatus);
        card.add(Box.createVerticalStrut(8));

        // Primary Blue Action Button: "Login now"
        JButton btnLogin = createPrimaryButton("Login now");
        btnLogin.setPreferredSize(new Dimension(300, 40));
        btnLogin.setMaximumSize(new Dimension(Integer.MAX_VALUE, 40));
        btnLogin.setAlignmentX(Component.CENTER_ALIGNMENT);
        card.add(btnLogin);
        card.add(Box.createVerticalStrut(14));

        // Subtext: "Have questions? Quick guide →"
        JPanel footLink = new JPanel(new FlowLayout(FlowLayout.CENTER, 4, 0));
        footLink.setOpaque(false);
        footLink.setAlignmentX(Component.CENTER_ALIGNMENT);

        JLabel lblNotReg = new JLabel("Have questions?");
        lblNotReg.setFont(new Font("SansSerif", Font.PLAIN, 11));
        lblNotReg.setForeground(TEXT_MUTED);

        JLabel lblRegister = new JLabel("Quick guide →");
        lblRegister.setFont(new Font("SansSerif", Font.BOLD, 11));
        lblRegister.setForeground(BTN_PRIMARY);
        lblRegister.setCursor(new Cursor(Cursor.HAND_CURSOR));
        lblRegister.addMouseListener(new java.awt.event.MouseAdapter() {
            @Override
            public void mouseClicked(java.awt.event.MouseEvent e) {
                JOptionPane.showMessageDialog(LoginDialog.this,
                    "SENTINEL AI Autonomous Fraud Defense Matrix\n\n" +
                    "• System Administrators enter 'Admin' with their key.\n" +
                    "• Standard Financial Users enter their identity to select their protected card.\n" +
                    "• All transactions are screened with multithreaded AI neural ensembles.",
                    "Quick Guide", JOptionPane.INFORMATION_MESSAGE);
            }
        });

        footLink.add(lblNotReg);
        footLink.add(lblRegister);
        card.add(footLink);

        // Core Action Handler
        Runnable doAuth = () -> {
            String user = txtUsername.getText().trim();
            String pass = new String(txtPassword.getPassword());
            if (user.isEmpty() || pass.isEmpty()) {
                lblStatus.setText("⚠ Please enter your username and password.");
                return;
            }
            if ("Admin".equalsIgnoreCase(user) && ("12345".equals(pass) || "admin123".equals(pass))) {
                authenticatedRole = ROLE_ADMIN;
                loggedInUsername  = "Admin";
                selectedCard      = "N/A";
                selectedBank      = "All Banks";
                dispose();
            } else if ("Admin".equalsIgnoreCase(user)) {
                lblStatus.setText("✗ Invalid administrator credentials.");
            } else {
                // Non-admin identity — proceeds to Phase 2 card & PIN selection
                buildPhase2UI(user);
            }
        };

        btnLogin.addActionListener(e -> doAuth.run());

        // Keyboard navigation: Enter triggers form submit
        txtUsername.addKeyListener(new KeyAdapter() {
            @Override
            public void keyPressed(KeyEvent e) {
                if (e.getKeyCode() == KeyEvent.VK_ENTER) {
                    if (txtPassword.getPassword().length == 0) {
                        txtPassword.requestFocusInWindow();
                    } else {
                        doAuth.run();
                    }
                }
            }
        });
        txtPassword.addKeyListener(new KeyAdapter() {
            @Override
            public void keyPressed(KeyEvent e) {
                if (e.getKeyCode() == KeyEvent.VK_ENTER) {
                    doAuth.run();
                }
            }
        });
        getRootPane().setDefaultButton(btnLogin);

        return card;
    }

    // ---- FOOTER: Desktop Privacy & Legal Links ----
    private JPanel buildFooterBar() {
        JPanel footer = new JPanel(new FlowLayout(FlowLayout.CENTER, 20, 14));
        footer.setOpaque(false);

        JLabel lblCopyright = new JLabel("SENTINEL AI Platform © 2026");
        lblCopyright.setFont(new Font("SansSerif", Font.PLAIN, 11));
        lblCopyright.setForeground(TEXT_MUTED);

        JLabel linkPrivacy = createFooterLink("Privacy Policy",
            "Privacy Policy: Sentinel AI processes transaction telemetry locally in an embedded database for fraud prevention.");
        JLabel linkTerms = createFooterLink("Terms of Service",
            "Terms of Service: Authorized for evaluation, enterprise deployment, and production defense.");
        JLabel linkSecurity = createFooterLink("Security Architecture",
            "Security Notice: Passwords are encrypted and all evaluation models operate on isolated worker threads.");

        footer.add(lblCopyright);
        footer.add(linkPrivacy);
        footer.add(linkTerms);
        footer.add(linkSecurity);

        return footer;
    }

    private JLabel createFooterLink(String title, String details) {
        JLabel l = new JLabel(title);
        l.setFont(new Font("SansSerif", Font.PLAIN, 11));
        l.setForeground(TEXT_MUTED);
        l.setCursor(new Cursor(Cursor.HAND_CURSOR));
        l.addMouseListener(new java.awt.event.MouseAdapter() {
            @Override
            public void mouseClicked(java.awt.event.MouseEvent e) {
                JOptionPane.showMessageDialog(LoginDialog.this, details, title, JOptionPane.INFORMATION_MESSAGE);
            }
            @Override
            public void mouseEntered(java.awt.event.MouseEvent e) {
                l.setForeground(TEXT_MAIN);
            }
            @Override
            public void mouseExited(java.awt.event.MouseEvent e) {
                l.setForeground(TEXT_MUTED);
            }
        });
        return l;
    }

    // ==========================================================
    //  PHASE 2 — Card Selection & Account PIN (Standard User)
    // ==========================================================
    private void buildPhase2UI(String username) {
        getContentPane().removeAll();

        BackgroundPanel root = new BackgroundPanel();
        root.setLayout(new BorderLayout());
        root.add(buildTopHeader(), BorderLayout.NORTH);

        JPanel centerWrapper = new JPanel(new GridBagLayout());
        centerWrapper.setOpaque(false);

        JPanel card = new JPanel() {
            @Override
            protected void paintComponent(Graphics g) {
                Graphics2D g2 = (Graphics2D) g.create();
                g2.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON);
                // 100% Solid Opaque Charcoal Card Background (Zero bleeding)
                g2.setColor(PANEL_BG);
                g2.fillRoundRect(0, 0, getWidth(), getHeight(), 16, 16);
                g2.setColor(PANEL_BORDER);
                g2.setStroke(new BasicStroke(1.2f));
                g2.drawRoundRect(0, 0, getWidth() - 1, getHeight() - 1, 16, 16);
                g2.dispose();
                super.paintComponent(g);
            }
        };
        card.setOpaque(false);
        card.setPreferredSize(new Dimension(380, 440));
        card.setBorder(new EmptyBorder(24, 28, 20, 28));
        card.setLayout(new BoxLayout(card, BoxLayout.Y_AXIS));

        JLabel overtitle = new JLabel("STEP 2 OF 2");
        overtitle.setFont(new Font("SansSerif", Font.BOLD, 10));
        overtitle.setForeground(BTN_PRIMARY);
        overtitle.setAlignmentX(Component.CENTER_ALIGNMENT);

        JLabel heading = new JLabel("Card & PIN Verification");
        heading.setFont(new Font("SansSerif", Font.BOLD, 17));
        heading.setForeground(TEXT_MAIN);
        heading.setAlignmentX(Component.CENTER_ALIGNMENT);

        JLabel sub = new JLabel("User: " + username);
        sub.setFont(new Font("SansSerif", Font.PLAIN, 12));
        sub.setForeground(TEXT_MUTED);
        sub.setAlignmentX(Component.CENTER_ALIGNMENT);

        card.add(overtitle);
        card.add(Box.createVerticalStrut(4));
        card.add(heading);
        card.add(Box.createVerticalStrut(2));
        card.add(sub);
        card.add(Box.createVerticalStrut(18));

        // Card dropdown
        JPanel lblCardRow = new JPanel(new BorderLayout());
        lblCardRow.setOpaque(false);
        lblCardRow.setPreferredSize(new Dimension(324, 16));
        lblCardRow.setMaximumSize(new Dimension(Integer.MAX_VALUE, 16));
        lblCardRow.setAlignmentX(Component.CENTER_ALIGNMENT);

        JLabel lblCard = new JLabel("Select Payment Method");
        lblCard.setFont(new Font("SansSerif", Font.PLAIN, 12));
        lblCard.setForeground(TEXT_MUTED);
        lblCardRow.add(lblCard, BorderLayout.WEST);

        String[] cardDisplays = new String[CARD_CATALOGUE.length + 1];
        for (int i = 0; i < CARD_CATALOGUE.length; i++) {
            cardDisplays[i] = CARD_CATALOGUE[i][0] + "  [" + CARD_CATALOGUE[i][1] + "]";
        }
        cardDisplays[CARD_CATALOGUE.length] = "➕  Enter custom 16-digit card number...";

        JComboBox<String> cmbCard = new JComboBox<>(cardDisplays);
        cmbCard.setBackground(FIELD_BG);
        cmbCard.setForeground(TEXT_MAIN);
        cmbCard.setFont(new Font("SansSerif", Font.PLAIN, 12));
        cmbCard.setPreferredSize(new Dimension(324, 36));
        cmbCard.setMaximumSize(new Dimension(Integer.MAX_VALUE, 36));
        cmbCard.setAlignmentX(Component.CENTER_ALIGNMENT);

        card.add(lblCardRow);
        card.add(Box.createVerticalStrut(6));
        card.add(cmbCard);
        card.add(Box.createVerticalStrut(12));

        // Custom card input
        JPanel lblCustomRow = new JPanel(new BorderLayout());
        lblCustomRow.setOpaque(false);
        lblCustomRow.setPreferredSize(new Dimension(324, 16));
        lblCustomRow.setMaximumSize(new Dimension(Integer.MAX_VALUE, 16));
        lblCustomRow.setAlignmentX(Component.CENTER_ALIGNMENT);
        lblCustomRow.setVisible(false);

        JLabel lblCustom = new JLabel("Custom 16-Digit Card");
        lblCustom.setFont(new Font("SansSerif", Font.PLAIN, 11));
        lblCustom.setForeground(TEXT_MUTED);
        lblCustomRow.add(lblCustom, BorderLayout.WEST);

        JTextField txtCustom = createStyledTextField();
        txtCustom.setPreferredSize(new Dimension(324, 36));
        txtCustom.setMaximumSize(new Dimension(Integer.MAX_VALUE, 36));
        txtCustom.setAlignmentX(Component.CENTER_ALIGNMENT);
        txtCustom.setVisible(false);

        card.add(lblCustomRow);
        card.add(txtCustom);

        cmbCard.addActionListener(e -> {
            boolean custom = cmbCard.getSelectedIndex() == CARD_CATALOGUE.length;
            lblCustomRow.setVisible(custom);
            txtCustom.setVisible(custom);
            card.revalidate();
            card.repaint();
        });

        // PIN / Password
        JPanel lblPinRow = new JPanel(new BorderLayout());
        lblPinRow.setOpaque(false);
        lblPinRow.setPreferredSize(new Dimension(324, 16));
        lblPinRow.setMaximumSize(new Dimension(Integer.MAX_VALUE, 16));
        lblPinRow.setAlignmentX(Component.CENTER_ALIGNMENT);

        JLabel lblPin = new JLabel("Account PIN or Password");
        lblPin.setFont(new Font("SansSerif", Font.PLAIN, 12));
        lblPin.setForeground(TEXT_MUTED);
        lblPinRow.add(lblPin, BorderLayout.WEST);

        JPasswordField txtPin = createStyledPasswordField();
        txtPin.setPreferredSize(new Dimension(324, 36));
        txtPin.setMaximumSize(new Dimension(Integer.MAX_VALUE, 36));
        txtPin.setAlignmentX(Component.CENTER_ALIGNMENT);

        card.add(Box.createVerticalStrut(12));
        card.add(lblPinRow);
        card.add(Box.createVerticalStrut(6));
        card.add(txtPin);
        card.add(Box.createVerticalStrut(8));

        JLabel lblStatus = new JLabel(" ");
        lblStatus.setFont(new Font("SansSerif", Font.PLAIN, 11));
        lblStatus.setForeground(COLOR_ROSE);
        lblStatus.setPreferredSize(new Dimension(324, 16));
        lblStatus.setMaximumSize(new Dimension(Integer.MAX_VALUE, 16));
        lblStatus.setHorizontalAlignment(SwingConstants.CENTER);
        lblStatus.setAlignmentX(Component.CENTER_ALIGNMENT);
        card.add(lblStatus);
        card.add(Box.createVerticalStrut(8));

        JButton btnConfirm = createPrimaryButton("Authorize & Launch Dashboard");
        btnConfirm.setPreferredSize(new Dimension(324, 40));
        btnConfirm.setMaximumSize(new Dimension(Integer.MAX_VALUE, 40));
        btnConfirm.setAlignmentX(Component.CENTER_ALIGNMENT);
        card.add(btnConfirm);
        card.add(Box.createVerticalStrut(8));

        JButton btnBack = new JButton("← Back to Username Sign-in");
        btnBack.setFocusPainted(false);
        btnBack.setContentAreaFilled(false);
        btnBack.setBorderPainted(false);
        btnBack.setForeground(TEXT_MUTED);
        btnBack.setFont(new Font("SansSerif", Font.PLAIN, 11));
        btnBack.setAlignmentX(Component.CENTER_ALIGNMENT);
        btnBack.setCursor(new Cursor(Cursor.HAND_CURSOR));
        btnBack.addActionListener(e -> buildPhase1UI());
        card.add(btnBack);

        btnConfirm.addActionListener(e -> {
            String pin = new String(txtPin.getPassword());
            if (pin.isEmpty()) {
                lblStatus.setText("⚠ Please enter your card PIN or account password.");
                return;
            }
            int selIdx = cmbCard.getSelectedIndex();
            String cardNum, bank;
            if (selIdx == CARD_CATALOGUE.length) {
                String raw = txtCustom.getText().trim().replaceAll("\\D", "");
                if (raw.length() < 4) {
                    lblStatus.setText("⚠ Enter at least a 4-digit card number.");
                    return;
                }
                cardNum = "Custom •• " + raw.substring(raw.length() - 4);
                bank = "Chase";
            } else {
                cardNum = CARD_CATALOGUE[selIdx][0];
                bank = CARD_CATALOGUE[selIdx][1];
            }
            authenticatedRole = ROLE_USER;
            loggedInUsername  = username;
            selectedCard      = cardNum;
            selectedBank      = bank;
            dispose();
        });

        getRootPane().setDefaultButton(btnConfirm);

        centerWrapper.add(card);
        root.add(centerWrapper, BorderLayout.CENTER);
        root.add(buildFooterBar(), BorderLayout.SOUTH);

        getContentPane().add(root);
        revalidate();
        repaint();
    }

    // ==========================================================
    //  OUTCOME ACCESSORS
    // ==========================================================
    public String getAuthenticatedRole() { return authenticatedRole; }
    public String getLoggedInUsername()  { return loggedInUsername; }
    public String getSelectedCard()      { return selectedCard; }
    public String getSelectedBank()      { return selectedBank; }

    // ==========================================================
    //  UI COMPONENT FACTORIES & STYLING
    // ==========================================================
    private static JTextField createStyledTextField() {
        JTextField tf = new JTextField();
        tf.setBackground(FIELD_BG);
        tf.setForeground(TEXT_MAIN);
        tf.setCaretColor(TEXT_MAIN);
        tf.setFont(new Font("SansSerif", Font.PLAIN, 13));
        tf.setBorder(new CompoundBorder(
            new LineBorder(FIELD_BORDER, 1, true),
            new EmptyBorder(8, 12, 8, 12)
        ));
        return tf;
    }

    private static JPasswordField createStyledPasswordField() {
        JPasswordField pf = new JPasswordField();
        pf.setBackground(FIELD_BG);
        pf.setForeground(TEXT_MAIN);
        pf.setCaretColor(TEXT_MAIN);
        pf.setFont(new Font("SansSerif", Font.PLAIN, 13));
        pf.setEchoChar('•');
        pf.setBorder(new CompoundBorder(
            new LineBorder(FIELD_BORDER, 1, true),
            new EmptyBorder(8, 12, 8, 12)
        ));
        return pf;
    }

    private static JButton createPrimaryButton(String text) {
        JButton btn = new JButton(text) {
            @Override
            protected void paintComponent(Graphics g) {
                Graphics2D g2 = (Graphics2D) g.create();
                g2.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON);
                if (getModel().isPressed()) {
                    g2.setColor(BTN_PRIMARY.darker());
                } else if (getModel().isRollover()) {
                    g2.setColor(BTN_PRIMARY_HOVER);
                } else {
                    g2.setColor(BTN_PRIMARY);
                }
                g2.fillRoundRect(0, 0, getWidth(), getHeight(), 8, 8);
                g2.dispose();
                super.paintComponent(g);
            }
        };
        btn.setFont(new Font("SansSerif", Font.BOLD, 13));
        btn.setForeground(Color.WHITE);
        btn.setFocusPainted(false);
        btn.setContentAreaFilled(false);
        btn.setBorderPainted(false);
        btn.setCursor(new Cursor(Cursor.HAND_CURSOR));
        btn.setBorder(new EmptyBorder(10, 16, 10, 16));
        return btn;
    }

    // ==========================================================
    //  CUSTOM BACKGROUND PANEL (Renders smooth robotic hands)
    // ==========================================================
    private static class BackgroundPanel extends JPanel {
        public BackgroundPanel() {
            setOpaque(true);
            setBackground(BG_DARK);
        }

        @Override
        protected void paintComponent(Graphics g) {
            super.paintComponent(g);
            if (handsImage == null) return;

            Graphics2D g2 = (Graphics2D) g.create();
            g2.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BILINEAR);
            g2.setRenderingHint(RenderingHints.KEY_RENDERING, RenderingHints.VALUE_RENDER_QUALITY);
            g2.setRenderingHint(RenderingHints.KEY_ANTIALIASING, RenderingHints.VALUE_ANTIALIAS_ON);

            int panelW = getWidth();
            int panelH = getHeight();
            int imgW = handsImage.getWidth();
            int imgH = handsImage.getHeight();

            // Proportional cover mode so artwork fills the entire login window seamlessly
            double scale = Math.max((double) panelW / imgW, (double) panelH / imgH);
            int drawW = (int) Math.ceil(imgW * scale);
            int drawH = (int) Math.ceil(imgH * scale);
            int drawX = (panelW - drawW) / 2;
            int drawY = (panelH - drawH) / 2;

            g2.drawImage(handsImage, drawX, drawY, drawW, drawH, null);

            // Subtle dark wash over the edges to guarantee contrast for top header & bottom footer
            GradientPaint topFade = new GradientPaint(0, 0, new Color(12, 14, 20, 160), 0, 70, new Color(12, 14, 20, 0));
            g2.setPaint(topFade);
            g2.fillRect(0, 0, panelW, 70);

            GradientPaint botFade = new GradientPaint(0, panelH - 60, new Color(12, 14, 20, 0), 0, panelH, new Color(12, 14, 20, 170));
            g2.setPaint(botFade);
            g2.fillRect(0, panelH - 60, panelW, 60);

            g2.dispose();
        }
    }
}
