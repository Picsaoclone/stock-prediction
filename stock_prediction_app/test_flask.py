"""Quick test to check if Flask can start"""
from flask import Flask, jsonify
import random

app = Flask(__name__)

@app.route('/')
def index():
    return "Flask is working!"

@app.route('/api/recommendations/<exchange>')
def get_recs(exchange):
    stocks = ['VCB', 'VHM', 'FPT', 'HPG', 'MSN', 'GAS', 'TCB', 'ACB']
    signals = ['MUA MẠNH', 'MUA', 'GIỮ', 'BÁN']
    
    recs = []
    for s in stocks:
        recs.append({
            'symbol': s,
            'signal': random.choice(signals),
            'confidence': round(random.uniform(60, 90), 1),
            'current_price': round(random.uniform(20000, 100000), -3),
            'predicted_change': round(random.uniform(-3, 3), 2)
        })
    
    buy = [r for r in recs if 'MUA' in r['signal']]
    sell = [r for r in recs if 'BÁN' in r['signal']]
    hold = [r for r in recs if 'GIỮ' in r['signal']]
    
    return jsonify({
        'exchange': exchange.upper(),
        'total_analyzed': len(recs),
        'buy': buy,
        'sell': sell,
        'hold': hold,
        'all': recs,
        'mock': True
    })

if __name__ == '__main__':
    print("✅ Starting test Flask server...")
    app.run(host='127.0.0.1', port=5000, debug=True)
