import pandas as pd
import numpy as np
import requests
import json
import re
from datetime import datetime, timedelta
from flask import Flask, request, jsonify, render_template_string
from flask_cors import CORS
import sqlite3
import io
from typing import Dict, List, Tuple
from dataclasses import dataclass
from enum import Enum

app = Flask(__name__)
CORS(app)

# Your Groq API key
API_KEY = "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"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

# Database setup
DB_NAME = "finance_ai.db"

class TransactionType(Enum):
    INCOME = "income"
    EXPENSE = "expense"
    TRANSFER = "transfer"

class Category(Enum):
    FOOD = "food"
    TRANSPORT = "transport"
    SHOPPING = "shopping"
    BILLS = "bills"
    ENTERTAINMENT = "entertainment"
    HEALTHCARE = "healthcare"
    EDUCATION = "education"
    INVESTMENT = "investment"
    SALARY = "salary"
    OTHER = "other"

@dataclass
class Transaction:
    date: datetime
    amount: float
    type: TransactionType
    category: Category
    description: str
    account: str
    balance: float = None

class SmartFinanceAI:
    def __init__(self):
        self.transactions: List[Transaction] = []
        self.investments = {}
        self.reminders = []
        self.init_database()
        
    def init_database(self):
        """Initialize SQLite database for financial data"""
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        # Create transactions table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                amount REAL NOT NULL,
                type TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT,
                account TEXT,
                balance REAL,
                sms_text TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Create investments table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS investments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT NOT NULL,
                amount REAL NOT NULL,
                current_value REAL,
                purchase_date TEXT,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Create reminders table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                due_date TEXT NOT NULL,
                amount REAL,
                type TEXT NOT NULL,
                is_completed BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Create financial summaries table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS financial_summaries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                total_income REAL,
                total_expenses REAL,
                net_savings REAL,
                investment_value REAL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        conn.commit()
        conn.close()
    
    def ask_ai(self, prompt, context=None):
        """Send message to Groq AI for financial advice"""
        headers = {
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json"
        }
        
        system_prompt = "You are an expert financial advisor and AI assistant. Provide accurate, helpful financial advice based on the user's data."
        if context:
            system_prompt += f"\n\nContext about user's finances:\n{context}"
        
        data = {
            "model": "openai/gpt-oss-120b",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt}
            ]
        }
        
        try:
            response = requests.post(GROQ_URL, headers=headers, json=data, timeout=30)
            if response.status_code == 200:
                return response.json()["choices"][0]["message"]["content"]
            return "AI service unavailable"
        except:
            return "AI service unavailable"
    
    def parse_sms_transaction(self, sms_text: str) -> Transaction:
        """Parse bank SMS to extract transaction details"""
        sms_text = sms_text.lower()
        
        # Common patterns for different banks
        patterns = {
            'amount': r'(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d{2})?)',
            'date': r'(\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\s+\d{2,4})',
            'account': r'(?:account|a/c)\s*(?:no\.?\s*)?([*x\d]+)',
            'balance': r'(?:balance|available|bal)\s*(?:is|:)?\s*(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d{2})?)'
        }
        
        # Extract amount
        amount_match = re.search(patterns['amount'], sms_text)
        amount = float(amount_match.group(1).replace(',', '')) if amount_match else 0
        
        # Determine transaction type
        if any(word in sms_text for word in ['credited', 'received', 'deposited', 'salary', 'credit']):
            trans_type = TransactionType.INCOME
        elif any(word in sms_text for word in ['debited', 'paid', 'spent', 'charged', 'withdrawn']):
            trans_type = TransactionType.EXPENSE
        else:
            trans_type = TransactionType.TRANSFER
        
        # Categorize transaction
        category = self.categorize_transaction(sms_text, amount, trans_type)
        
        # Extract date (use current date if not found)
        date_match = re.search(patterns['date'], sms_text)
        if date_match:
            try:
                date_str = date_match.group(1)
                date = datetime.strptime(date_str, '%d-%m-%Y') if '-' in date_str else datetime.strptime(date_str, '%d %b %Y')
            except:
                date = datetime.now()
        else:
            date = datetime.now()
        
        # Extract account
        account_match = re.search(patterns['account'], sms_text)
        account = account_match.group(1) if account_match else "Unknown"
        
        # Extract balance
        balance_match = re.search(patterns['balance'], sms_text)
        balance = float(balance_match.group(1).replace(',', '')) if balance_match else None
        
        # Create description
        description = sms_text[:100]  # Truncate for storage
        
        return Transaction(
            date=date,
            amount=amount,
            type=trans_type,
            category=category,
            description=description,
            account=account,
            balance=balance
        )
    
    def categorize_transaction(self, sms_text: str, amount: float, trans_type: TransactionType) -> Category:
        """Automatically categorize transactions based on SMS content"""
        text = sms_text.lower()
        
        # Income categories
        if trans_type == TransactionType.INCOME:
            if any(word in text for word in ['salary', 'payroll', 'wages']):
                return Category.SALARY
            elif any(word in text for word in ['interest', 'dividend', 'return']):
                return Category.INVESTMENT
            else:
                return Category.OTHER
        
        # Expense categories
        expense_keywords = {
            Category.FOOD: ['food', 'restaurant', 'swiggy', 'zomato', 'domino', 'pizza', 'meal', 'dining'],
            Category.TRANSPORT: ['uber', 'ola', 'taxi', 'metro', 'bus', 'train', 'fuel', 'petrol', 'diesel'],
            Category.SHOPPING: ['amazon', 'flipkart', 'myntra', 'ajio', 'shopping', 'store', 'mall', 'purchase'],
            Category.BILLS: ['electricity', 'water', 'phone', 'internet', 'rent', 'emi', 'loan', 'bill'],
            Category.ENTERTAINMENT: ['netflix', 'prime', 'spotify', 'movie', 'game', 'entertainment'],
            Category.HEALTHCARE: ['hospital', 'medicine', 'doctor', 'pharmacy', 'health'],
            Category.EDUCATION: ['school', 'college', 'fees', 'education', 'course']
        }
        
        for category, keywords in expense_keywords.items():
            if any(keyword in text for keyword in keywords):
                return category
        
        return Category.OTHER
    
    def add_transaction(self, sms_text: str) -> bool:
        """Add transaction from SMS text"""
        try:
            transaction = self.parse_sms_transaction(sms_text)
            self.transactions.append(transaction)
            
            # Store in database
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            
            cursor.execute('''
                INSERT INTO transactions (date, amount, type, category, description, account, balance, sms_text)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                transaction.date.isoformat(),
                transaction.amount,
                transaction.type.value,
                transaction.category.value,
                transaction.description,
                transaction.account,
                transaction.balance,
                sms_text
            ))
            
            conn.commit()
            conn.close()
            
            # Check for bill reminders
            self.check_bill_reminders(transaction)
            
            return True
        except Exception as e:
            print(f"Error adding transaction: {e}")
            return False
    
    def check_bill_reminders(self, transaction: Transaction):
        """Check if transaction should trigger a reminder"""
        if transaction.category == Category.BILLS:
            # Create reminder for next month's bill
            next_month = datetime.now() + timedelta(days=30)
            reminder = {
                'title': f"Bill Payment Reminder - {transaction.description[:30]}",
                'due_date': next_month.isoformat(),
                'amount': transaction.amount,
                'type': 'bill_payment'
            }
            self.add_reminder(reminder)
    
    def get_financial_summary(self, days: int = 30) -> Dict:
        """Get financial summary for specified period"""
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        cutoff_date = (datetime.now() - timedelta(days=days)).isoformat()
        
        cursor.execute('''
            SELECT type, category, SUM(amount) as total, COUNT(*) as count
            FROM transactions 
            WHERE date >= ?
            GROUP BY type, category
        ''', (cutoff_date,))
        
        results = cursor.fetchall()
        conn.close()
        
        summary = {
            'total_income': 0,
            'total_expenses': 0,
            'category_breakdown': {},
            'transaction_count': 0
        }
        
        for row in results:
            trans_type, category, total, count = row
            summary['transaction_count'] += count
            
            if trans_type == 'income':
                summary['total_income'] += total
            else:
                summary['total_expenses'] += total
            
            summary['category_breakdown'][category] = {
                'total': total,
                'count': count,
                'type': trans_type
            }
        
        summary['net_savings'] = summary['total_income'] - summary['total_expenses']
        summary['savings_rate'] = (summary['net_savings'] / summary['total_income'] * 100) if summary['total_income'] > 0 else 0
        
        return summary
    
    def get_investment_recommendations(self, risk_level: str = "moderate") -> Dict:
        """Get AI-powered investment recommendations"""
        summary = self.get_financial_summary()
        
        context = f"""
        User's Financial Profile:
        - Monthly Income: ₹{summary['total_income']:,.2f}
        - Monthly Expenses: ₹{summary['total_expenses']:,.2f}
        - Monthly Savings: ₹{summary['net_savings']:,.2f}
        - Savings Rate: {summary['savings_rate']:.1f}%
        - Risk Tolerance: {risk_level}
        - Top Spending Categories: {list(summary['category_breakdown'].keys())[:3]}
        """
        
        prompt = f"""
        Based on the user's financial profile above, provide personalized investment recommendations.
        Consider their risk level ({risk_level}) and suggest a mix of:
        - Gold/Silver (low risk)
        - Stocks (medium-high risk)
        - Mutual Funds (medium risk)
        - Fixed Deposits (low risk)
        
        Provide specific allocation percentages and reasoning in JSON format:
        {{
            "recommendations": [
                {{
                    "asset_type": "Gold",
                    "allocation_percentage": 20,
                    "reason": "Safe haven investment",
                    "expected_return": "6-8%"
                }}
            ]
        }}
        """
        
        ai_response = self.ask_ai(prompt, context)
        
        try:
            return json.loads(ai_response)
        except:
            return {
                "recommendations": [
                    {
                        "asset_type": "Mutual Funds",
                        "allocation_percentage": 40,
                        "reason": "Diversified professional management",
                        "expected_return": "10-12%"
                    },
                    {
                        "asset_type": "Stocks",
                        "allocation_percentage": 30,
                        "reason": "Higher growth potential",
                        "expected_return": "12-15%"
                    },
                    {
                        "asset_type": "Gold",
                        "allocation_percentage": 20,
                        "reason": "Inflation hedge and safety",
                        "expected_return": "6-8%"
                    },
                    {
                        "asset_type": "Fixed Deposits",
                        "allocation_percentage": 10,
                        "reason": "Guaranteed returns and liquidity",
                        "expected_return": "5-7%"
                    }
                ]
            }
    
    def add_investment(self, investment_type: str, amount: float):
        """Add investment to portfolio"""
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO investments (type, amount, purchase_date)
            VALUES (?, ?, ?)
        ''', (investment_type, amount, datetime.now().isoformat()))
        
        conn.commit()
        conn.close()
    
    def get_portfolio_summary(self) -> Dict:
        """Get investment portfolio summary"""
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT type, SUM(amount) as total_amount, COUNT(*) as count
            FROM investments
            GROUP BY type
        ''')
        
        results = cursor.fetchall()
        conn.close()
        
        portfolio = {
            'total_invested': 0,
            'investments': {},
            'diversification': {}
        }
        
        for row in results:
            inv_type, amount, count = row
            portfolio['total_invested'] += amount
            portfolio['investments'][inv_type] = {
                'amount': amount,
                'count': count,
                'percentage': 0  # Will calculate below
            }
        
        # Calculate percentages
        for inv_type in portfolio['investments']:
            if portfolio['total_invested'] > 0:
                portfolio['investments'][inv_type]['percentage'] = (
                    portfolio['investments'][inv_type]['amount'] / portfolio['total_invested'] * 100
                )
        
        return portfolio
    
    def add_reminder(self, reminder: Dict):
        """Add financial reminder"""
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO reminders (title, due_date, amount, type)
            VALUES (?, ?, ?, ?)
        ''', (reminder['title'], reminder['due_date'], reminder.get('amount'), reminder['type']))
        
        conn.commit()
        conn.close()
    
    def get_upcoming_reminders(self, days: int = 7) -> List[Dict]:
        """Get upcoming financial reminders"""
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        cutoff_date = (datetime.now() + timedelta(days=days)).isoformat()
        
        cursor.execute('''
            SELECT title, due_date, amount, type
            FROM reminders
            WHERE due_date <= ? AND is_completed = FALSE
            ORDER BY due_date
        ''', (cutoff_date,))
        
        results = cursor.fetchall()
        conn.close()
        
        reminders = []
        for row in results:
            reminders.append({
                'title': row[0],
                'due_date': row[1],
                'amount': row[2],
                'type': row[3],
                'days_until': (datetime.fromisoformat(row[1]) - datetime.now()).days
            })
        
        return reminders

# Global finance AI instance
finance_ai = SmartFinanceAI()

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Smart Personal Finance AI Agent</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: #f0f8ff; }
        .container { max-width: 1400px; margin: 0 auto; padding: 20px; }
        .header { background: linear-gradient(135deg, #1e3c72, #2a5298); color: white; padding: 2rem; border-radius: 15px; margin-bottom: 2rem; text-align: center; }
        .dashboard-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 1.5rem; }
        .card { background: white; padding: 1.5rem; border-radius: 12px; box-shadow: 0 4px 15px rgba(0,0,0,0.1); transition: transform 0.3s; }
        .card:hover { transform: translateY(-5px); }
        .card h3 { color: #1e3c72; margin-bottom: 1rem; border-bottom: 2px solid #2a5298; padding-bottom: 0.5rem; }
        .summary-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 1rem; margin-bottom: 1rem; }
        .stat-item { text-align: center; padding: 1rem; background: #f8f9fa; border-radius: 8px; }
        .stat-value { font-size: 1.8rem; font-weight: bold; color: #2a5298; }
        .stat-label { font-size: 0.9rem; color: #666; margin-top: 0.5rem; }
        .sms-input { width: 100%; padding: 1rem; border: 2px solid #ddd; border-radius: 8px; font-size: 1rem; margin-bottom: 1rem; }
        .sms-input:focus { border-color: #2a5298; outline: none; }
        .btn { background: #2a5298; color: white; padding: 10px 20px; border: none; border-radius: 6px; cursor: pointer; margin: 5px; transition: background 0.3s; }
        .btn:hover { background: #1e3c72; }
        .btn-success { background: #28a745; }
        .btn-success:hover { background: #218838; }
        .btn-warning { background: #ffc107; color: #212529; }
        .btn-warning:hover { background: #e0a800; }
        .transaction-list { max-height: 300px; overflow-y: auto; }
        .transaction-item { padding: 0.75rem; border-bottom: 1px solid #eee; display: flex; justify-content: space-between; align-items: center; }
        .transaction-item:hover { background: #f8f9fa; }
        .income { color: #28a745; }
        .expense { color: #dc3545; }
        .reminder-item { padding: 0.75rem; margin: 0.5rem 0; background: #fff3cd; border-left: 4px solid #ffc107; border-radius: 4px; }
        .investment-item { padding: 0.75rem; margin: 0.5rem 0; background: #d1ecf1; border-left: 4px solid #17a2b8; border-radius: 4px; }
        .chart-container { height: 300px; margin: 1rem 0; }
        .category-chart { display: flex; justify-content: space-around; align-items: flex-end; height: 200px; margin: 1rem 0; }
        .category-bar { width: 40px; background: #2a5298; margin: 0 5px; border-radius: 4px 4px 0 0; position: relative; }
        .category-label { position: absolute; bottom: -25px; left: 50%; transform: translateX(-50%); font-size: 0.8rem; white-space: nowrap; }
        .loading { text-align: center; padding: 2rem; }
        .spinner { border: 4px solid #f3f3f3; border-top: 4px solid #2a5298; border-radius: 50%; width: 40px; height: 40px; animation: spin 1s linear infinite; margin: 0 auto; }
        @keyframes spin { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>💰 Smart Personal Finance AI Agent</h1>
            <p>Automated SMS Transaction Analysis • Smart Reminders • Investment Recommendations</p>
        </div>

        <div class="dashboard-grid">
            <!-- SMS Transaction Input -->
            <div class="card">
                <h3>📱 Add Transaction via SMS</h3>
                <textarea class="sms-input" id="smsInput" placeholder="Paste your bank SMS message here...&#10;Example: 'Your account *1234 has been debited with Rs.500.00 on 15-03-2026 at SWIGGY. Available balance: Rs.45,000.00'"></textarea>
                <button class="btn" onclick="addTransaction()">Parse & Add Transaction</button>
                <button class="btn btn-success" onclick="loadSampleSMS()">Load Sample SMS</button>
            </div>

            <!-- Financial Summary -->
            <div class="card">
                <h3>📊 Financial Summary (Last 30 Days)</h3>
                <div class="summary-stats" id="summaryStats">
                    <div class="stat-item">
                        <div class="stat-value">₹0</div>
                        <div class="stat-label">Total Income</div>
                    </div>
                    <div class="stat-item">
                        <div class="stat-value">₹0</div>
                        <div class="stat-label">Total Expenses</div>
                    </div>
                    <div class="stat-item">
                        <div class="stat-value">₹0</div>
                        <div class="stat-label">Net Savings</div>
                    </div>
                    <div class="stat-item">
                        <div class="stat-value">0%</div>
                        <div class="stat-label">Savings Rate</div>
                    </div>
                </div>
                <button class="btn" onclick="refreshSummary()">Refresh Summary</button>
            </div>

            <!-- Recent Transactions -->
            <div class="card">
                <h3>💳 Recent Transactions</h3>
                <div class="transaction-list" id="transactionList"></div>
                <button class="btn" onclick="loadTransactions()">Load Transactions</button>
            </div>

            <!-- Investment Recommendations -->
            <div class="card">
                <h3>📈 Investment Recommendations</h3>
                <div id="investmentRecommendations"></div>
                <select id="riskLevel" style="padding: 0.5rem; margin: 1rem 0; width: 100%;">
                    <option value="conservative">Conservative</option>
                    <option value="moderate" selected>Moderate</option>
                    <option value="aggressive">Aggressive</option>
                </select>
                <button class="btn" onclick="getRecommendations()">Get Recommendations</button>
            </div>

            <!-- Portfolio Summary -->
            <div class="card">
                <h3>💼 Investment Portfolio</h3>
                <div id="portfolioSummary"></div>
                <button class="btn" onclick="loadPortfolio()">Load Portfolio</button>
            </div>

            <!-- Upcoming Reminders -->
            <div class="card">
                <h3>⏰ Upcoming Reminders (Next 7 Days)</h3>
                <div id="upcomingReminders"></div>
                <button class="btn" onclick="loadReminders()">Load Reminders</button>
            </div>

            <!-- Add Investment -->
            <div class="card">
                <h3>➕ Add Investment</h3>
                <div style="margin-bottom: 1rem;">
                    <input type="text" id="investmentType" placeholder="Investment Type (e.g., Gold, Stocks, Mutual Funds)" style="width: 100%; padding: 0.5rem; margin-bottom: 0.5rem;">
                    <input type="number" id="investmentAmount" placeholder="Amount (₹)" style="width: 100%; padding: 0.5rem;">
                </div>
                <button class="btn btn-success" onclick="addInvestment()">Add Investment</button>
            </div>

            <!-- Category Breakdown -->
            <div class="card" style="grid-column: span 2;">
                <h3>📊 Spending by Category</h3>
                <div class="category-chart" id="categoryChart"></div>
            </div>
        </div>

        <div id="loadingSection" class="loading hidden">
            <div class="spinner"></div>
            <p>Processing...</p>
        </div>
    </div>

    <script>
        let currentData = {
            summary: null,
            transactions: [],
            portfolio: null,
            recommendations: null,
            reminders: []
        };

        function showLoading() {
            document.getElementById('loadingSection').classList.remove('hidden');
        }

        function hideLoading() {
            document.getElementById('loadingSection').classList.add('hidden');
        }

        function formatCurrency(amount) {
            return '₹' + parseFloat(amount).toLocaleString('en-IN', { minimumFractionDigits: 2 });
        }

        function addTransaction() {
            const smsText = document.getElementById('smsInput').value.trim();
            if (!smsText) {
                alert('Please enter SMS text');
                return;
            }

            showLoading();

            fetch('/add_transaction', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ sms_text: smsText })
            })
            .then(response => response.json())
            .then(data => {
                hideLoading();
                if (data.success) {
                    alert('Transaction added successfully!');
                    document.getElementById('smsInput').value = '';
                    refreshSummary();
                    loadTransactions();
                } else {
                    alert('Error: ' + data.error);
                }
            })
            .catch(error => {
                hideLoading();
                alert('Failed to add transaction: ' + error);
            });
        }

        function loadSampleSMS() {
            const sampleSMS = `Your account *4532 has been debited with Rs.1,250.00 on 15-03-2026 at AMAZON IN. Available balance: Rs.48,750.00`;
            document.getElementById('smsInput').value = sampleSMS;
        }

        function refreshSummary() {
            showLoading();

            fetch('/financial_summary')
            .then(response => response.json())
            .then(data => {
                hideLoading();
                currentData.summary = data;
                displaySummary();
                displayCategoryChart();
            })
            .catch(error => {
                hideLoading();
                console.error('Failed to load summary:', error);
            });
        }

        function displaySummary() {
            const summary = currentData.summary;
            if (!summary) return;

            const statsHtml = `
                <div class="stat-item">
                    <div class="stat-value">${formatCurrency(summary.total_income)}</div>
                    <div class="stat-label">Total Income</div>
                </div>
                <div class="stat-item">
                    <div class="stat-value">${formatCurrency(summary.total_expenses)}</div>
                    <div class="stat-label">Total Expenses</div>
                </div>
                <div class="stat-item">
                    <div class="stat-value">${formatCurrency(summary.net_savings)}</div>
                    <div class="stat-label">Net Savings</div>
                </div>
                <div class="stat-item">
                    <div class="stat-value">${summary.savings_rate.toFixed(1)}%</div>
                    <div class="stat-label">Savings Rate</div>
                </div>
            `;

            document.getElementById('summaryStats').innerHTML = statsHtml;
        }

        function displayCategoryChart() {
            const summary = currentData.summary;
            if (!summary || !summary.category_breakdown) return;

            const categories = Object.entries(summary.category_breakdown)
                .filter(([cat, data]) => data.type === 'expense')
                .map(([cat, data]) => ({ category: cat, amount: data.total }))
                .sort((a, b) => b.amount - a.amount)
                .slice(0, 6);

            const maxAmount = Math.max(...categories.map(c => c.amount));
            const chartHtml = categories.map(cat => {
                const height = (cat.amount / maxAmount) * 180;
                return `
                    <div class="category-bar" style="height: ${height}px;">
                        <div class="category-label">${cat.category}</div>
                    </div>
                `;
            }).join('');

            document.getElementById('categoryChart').innerHTML = chartHtml || '<p>No expense data available</p>';
        }

        function loadTransactions() {
            showLoading();

            fetch('/transactions')
            .then(response => response.json())
            .then(data => {
                hideLoading();
                currentData.transactions = data;
                displayTransactions();
            })
            .catch(error => {
                hideLoading();
                console.error('Failed to load transactions:', error);
            });
        }

        function displayTransactions() {
            const transactions = currentData.transactions.slice(0, 10);
            const html = transactions.map(trans => `
                <div class="transaction-item">
                    <div>
                        <strong>${trans.description.substring(0, 50)}...</strong><br>
                        <small>${trans.category} • ${new Date(trans.date).toLocaleDateString()}</small>
                    </div>
                    <div class="${trans.type}">
                        <strong>${trans.type === 'income' ? '+' : '-'}${formatCurrency(trans.amount)}</strong>
                    </div>
                </div>
            `).join('');

            document.getElementById('transactionList').innerHTML = html || '<p>No transactions found</p>';
        }

        function getRecommendations() {
            const riskLevel = document.getElementById('riskLevel').value;
            showLoading();

            fetch('/investment_recommendations', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ risk_level: riskLevel })
            })
            .then(response => response.json())
            .then(data => {
                hideLoading();
                currentData.recommendations = data;
                displayRecommendations();
            })
            .catch(error => {
                hideLoading();
                console.error('Failed to get recommendations:', error);
            });
        }

        function displayRecommendations() {
            const recommendations = currentData.recommendations;
            if (!recommendations || !recommendations.recommendations) return;

            const html = recommendations.recommendations.map(rec => `
                <div class="investment-item">
                    <strong>${rec.asset_type}</strong><br>
                    Allocation: ${rec.allocation_percentage}%<br>
                    Expected Return: ${rec.expected_return}<br>
                    <small>${rec.reason}</small>
                </div>
            `).join('');

            document.getElementById('investmentRecommendations').innerHTML = html;
        }

        function loadPortfolio() {
            showLoading();

            fetch('/portfolio')
            .then(response => response.json())
            .then(data => {
                hideLoading();
                currentData.portfolio = data;
                displayPortfolio();
            })
            .catch(error => {
                hideLoading();
                console.error('Failed to load portfolio:', error);
            });
        }

        function displayPortfolio() {
            const portfolio = currentData.portfolio;
            if (!portfolio) return;

            const html = `
                <p><strong>Total Invested:</strong> ${formatCurrency(portfolio.total_invested)}</p>
                ${Object.entries(portfolio.investments).map(([type, data]) => `
                    <div class="investment-item">
                        <strong>${type}:</strong> ${formatCurrency(data.amount)} (${data.percentage.toFixed(1)}%)
                    </div>
                `).join('')}
            `;

            document.getElementById('portfolioSummary').innerHTML = html || '<p>No investments found</p>';
        }

        function loadReminders() {
            showLoading();

            fetch('/reminders')
            .then(response => response.json())
            .then(data => {
                hideLoading();
                currentData.reminders = data;
                displayReminders();
            })
            .catch(error => {
                hideLoading();
                console.error('Failed to load reminders:', error);
            });
        }

        function displayReminders() {
            const reminders = currentData.reminders;
            if (!reminders) return;

            const html = reminders.map(reminder => `
                <div class="reminder-item">
                    <strong>${reminder.title}</strong><br>
                    Due: ${new Date(reminder.due_date).toLocaleDateString()} (${reminder.days_until} days)<br>
                    ${reminder.amount ? `Amount: ${formatCurrency(reminder.amount)}` : ''}
                </div>
            `).join('');

            document.getElementById('upcomingReminders').innerHTML = html || '<p>No upcoming reminders</p>';
        }

        function addInvestment() {
            const type = document.getElementById('investmentType').value.trim();
            const amount = parseFloat(document.getElementById('investmentAmount').value);

            if (!type || !amount) {
                alert('Please enter investment type and amount');
                return;
            }

            showLoading();

            fetch('/add_investment', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ type, amount })
            })
            .then(response => response.json())
            .then(data => {
                hideLoading();
                if (data.success) {
                    alert('Investment added successfully!');
                    document.getElementById('investmentType').value = '';
                    document.getElementById('investmentAmount').value = '';
                    loadPortfolio();
                } else {
                    alert('Error: ' + data.error);
                }
            })
            .catch(error => {
                hideLoading();
                alert('Failed to add investment: ' + error);
            });
        }

        // Load initial data
        window.onload = function() {
            refreshSummary();
        };
    </script>
</body>
</html>
"""

@app.route('/')
def home():
    return HTML_TEMPLATE

@app.route('/add_transaction', methods=['POST'])
def add_transaction():
    try:
        data = request.get_json()
        sms_text = data.get('sms_text', '')
        
        if not sms_text:
            return jsonify({'error': 'SMS text is required'}), 400
        
        success = finance_ai.add_transaction(sms_text)
        
        return jsonify({
            'success': success,
            'message': 'Transaction added successfully' if success else 'Failed to parse transaction'
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/financial_summary', methods=['GET'])
def get_financial_summary():
    try:
        summary = finance_ai.get_financial_summary()
        return jsonify(summary)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/transactions', methods=['GET'])
def get_transactions():
    try:
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT date, amount, type, category, description, account, balance
            FROM transactions
            ORDER BY date DESC
            LIMIT 50
        ''')
        
        transactions = []
        for row in cursor.fetchall():
            transactions.append({
                'date': row[0],
                'amount': row[1],
                'type': row[2],
                'category': row[3],
                'description': row[4],
                'account': row[5],
                'balance': row[6]
            })
        
        conn.close()
        return jsonify(transactions)
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/investment_recommendations', methods=['POST'])
def get_investment_recommendations():
    try:
        data = request.get_json()
        risk_level = data.get('risk_level', 'moderate')
        
        recommendations = finance_ai.get_investment_recommendations(risk_level)
        return jsonify(recommendations)
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/portfolio', methods=['GET'])
def get_portfolio():
    try:
        portfolio = finance_ai.get_portfolio_summary()
        return jsonify(portfolio)
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/add_investment', methods=['POST'])
def add_investment():
    try:
        data = request.get_json()
        investment_type = data.get('type', '')
        amount = data.get('amount', 0)
        
        if not investment_type or amount <= 0:
            return jsonify({'error': 'Invalid investment data'}), 400
        
        finance_ai.add_investment(investment_type, amount)
        
        return jsonify({
            'success': True,
            'message': 'Investment added successfully'
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/reminders', methods=['GET'])
def get_reminders():
    try:
        reminders = finance_ai.get_upcoming_reminders()
        return jsonify(reminders)
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    print("💰 Smart Personal Finance AI Agent Starting...")
    print("📊 Open your browser and go to: http://localhost:5003")
    print("📱 Features: SMS Transaction Parsing • Smart Reminders • Investment Recommendations")
    print("Press Ctrl+C to stop the server")
    
    app.run(debug=True, host='0.0.0.0', port=5003)
