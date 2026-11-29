package com.sentinel.ui;

import javax.imageio.ImageIO;
import javax.swing.*;
import java.awt.*;
import java.awt.image.BufferedImage;
import java.io.File;

public class LoginScreenshotCapture {
    public static void main(String[] args) throws Exception {
        SwingUtilities.invokeLater(() -> {
            try {
                JFrame dummy = new JFrame();
                dummy.setDefaultCloseOperation(JFrame.EXIT_ON_CLOSE);

                LoginDialog dlg = new LoginDialog(dummy);
                dlg.setSize(1024, 620);
                dlg.setLocationRelativeTo(null);
                dlg.setVisible(true); // modal dialog blocks until closed or captured
            } catch (Exception e) {
                e.printStackTrace();
            }
        });

        // Background thread to take screenshot after dialog is shown
        new Thread(() -> {
            try {
                Thread.sleep(1500);
                // Capture dialog window
                for (Window w : Window.getWindows()) {
                    if (w instanceof JDialog && w.isShowing()) {
                        BufferedImage img = new BufferedImage(w.getWidth(), w.getHeight(), BufferedImage.TYPE_INT_ARGB);
                        Graphics2D g = img.createGraphics();
                        w.paint(g);
                        g.dispose();
                        File out = new File("C:/Users/PLAY/.gemini/antigravity/scratch/ai-fraud-detection-java/login_redesign_screenshot.png");
                        ImageIO.write(img, "PNG", out);
                        System.out.println("Screenshot captured to: " + out.getAbsolutePath());
                        System.exit(0);
                    }
                }
            } catch (Exception e) {
                e.printStackTrace();
                System.exit(1);
            }
        }).start();
    }
}
