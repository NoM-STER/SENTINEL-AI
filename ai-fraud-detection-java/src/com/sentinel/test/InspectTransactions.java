package com.sentinel.test;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.ResultSet;
import java.sql.Statement;

public class InspectTransactions {
    public static void main(String[] args) {
        try {
            Connection conn = DriverManager.getConnection("jdbc:sqlite:sentinel_fraud.db");
            Statement stmt = conn.createStatement();
            
            System.out.println("=== USER-SUBMITTED TRANSACTIONS (TX-USR-%) ===");
            ResultSet rs = stmt.executeQuery(
                "SELECT tx_id, user_id, user_name, card_masked, bank, amount, tx_timestamp, " +
                "ip_address, location, device_hash, is_vpn_tor, risk_score, verdict, dominant_threat " +
                "FROM transactions " +
                "WHERE tx_id LIKE 'TX-USR-%' " +
                "ORDER BY tx_timestamp DESC LIMIT 15"
            );
            
            while (rs.next()) {
                System.out.println("--------------------------------------------------");
                System.out.println("ID:             " + rs.getString("tx_id"));
                System.out.println("User ID:        " + rs.getString("user_id"));
                System.out.println("User Name:      " + rs.getString("user_name"));
                System.out.println("Card Masked:    " + rs.getString("card_masked"));
                System.out.println("Bank:           " + rs.getString("bank"));
                System.out.println("Amount:         $" + rs.getDouble("amount"));
                System.out.println("Timestamp:      " + rs.getLong("tx_timestamp"));
                System.out.println("IP Address:     " + rs.getString("ip_address"));
                System.out.println("Location:       " + rs.getString("location"));
                System.out.println("Device Hash:    " + rs.getString("device_hash"));
                System.out.println("Is Tor/VPN:     " + rs.getInt("is_vpn_tor"));
                System.out.println("Risk Score:     " + rs.getInt("risk_score"));
                System.out.println("Verdict:        " + rs.getString("verdict"));
                System.out.println("Threat Signal:  " + rs.getString("dominant_threat"));
            }
            conn.close();
        } catch (Exception e) {
            e.printStackTrace();
        }
    }
}
