from flask import Flask, render_template, request, redirect, url_for, flash
import sqlite3
import os

app = Flask(__name__)
app.secret_key = 'al_marche_secure_key'

def get_db():
    conn = sqlite3.connect('marche.db')
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db() as conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS rooms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            owner_phone TEXT NOT NULL,
            wilaya TEXT NOT NULL,
            wallet_balance REAL DEFAULT 500.0,
            allow_negotiation INTEGER DEFAULT 1,
            theme_color TEXT DEFAULT '#1b4332',
            music_url TEXT DEFAULT ''
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_id INTEGER,
            title TEXT NOT NULL,
            price REAL NOT NULL,
            min_negotiable_price REAL,
            FOREIGN KEY(room_id) REFERENCES rooms(id)
        )''')
        conn.execute('''CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER,
            buyer_name TEXT NOT NULL,
            buyer_phone TEXT NOT NULL,
            offered_price REAL NOT NULL,
            status TEXT DEFAULT 'pending',
            commission REAL DEFAULT 0.0
        )''')

init_db()

@app.route('/')
def index():
    conn = get_db()
    rooms = conn.execute('SELECT * FROM rooms WHERE wallet_balance >= 10').fetchall()
    products = conn.execute('''
        SELECT products.*, rooms.name as room_name, rooms.allow_negotiation, rooms.theme_color, rooms.wilaya, rooms.music_url
        FROM products JOIN rooms ON products.room_id = rooms.id
        WHERE rooms.wallet_balance >= 10
    ''').fetchall()
    return render_template('index.html', rooms=rooms, products=products)

@app.route('/create_room', methods=['POST'])
def create_room():
    name = request.form['name']
    phone = request.form['phone']
    wilaya = request.form['wilaya']
    allow_neg = 1 if 'allow_neg' in request.form else 0
    color = request.form.get('theme_color', '#1b4332')
    music_url = request.form.get('music_url', '').strip()
    
    conn = get_db()
    cur = conn.execute('INSERT INTO rooms (name, owner_phone, wilaya, allow_negotiation, theme_color, music_url) VALUES (?, ?, ?, ?, ?, ?)',
                       (name, phone, wilaya, allow_neg, color, music_url))
    conn.commit()
    return redirect(url_for('dashboard', room_id=cur.lastrowid))

@app.route('/dashboard/<int:room_id>')
def dashboard(room_id):
    conn = get_db()
    room = conn.execute('SELECT * FROM rooms WHERE id = ?', (room_id,)).fetchone()
    products = conn.execute('SELECT * FROM products WHERE room_id = ?', (room_id,)).fetchall()
    orders = conn.execute('''
        SELECT orders.*, products.title, products.price as original_price 
        FROM orders JOIN products ON orders.product_id = products.id 
        WHERE products.room_id = ? ORDER BY orders.id DESC
    ''', (room_id,)).fetchall()
    return render_template('dashboard.html', room=room, products=products, orders=orders)

@app.route('/add_product/<int:room_id>', methods=['POST'])
def add_product(room_id):
    title = request.form['title']
    price = float(request.form['price'])
    min_price = float(request.form.get('min_price') or price)
    
    conn = get_db()
    conn.execute('INSERT INTO products (room_id, title, price, min_negotiable_price) VALUES (?, ?, ?, ?)',
                 (room_id, title, price, min_price))
    conn.commit()
    return redirect(url_for('dashboard', room_id=room_id))

@app.route('/buy_or_negotiate/<int:product_id>', methods=['POST'])
def buy_or_negotiate(product_id):
    buyer_name = request.form['buyer_name']
    buyer_phone = request.form['buyer_phone']
    offered_price = float(request.form['offered_price'])
    
    conn = get_db()
    product = conn.execute('SELECT * FROM products WHERE id = ?', (product_id,)).fetchone()
    room = conn.execute('SELECT * FROM rooms WHERE id = ?', (product['room_id'],)).fetchone()
    
    if offered_price < product['min_negotiable_price']:
        flash('عذرًا، السعر المقترح أقل من الحد الأدنى الذي يقبله التاجر.')
        return redirect(url_for('index'))
    
    if offered_price >= product['price']:
        commission = round(product['price'] * 0.10, 2)
        if room['wallet_balance'] >= commission:
            conn.execute('UPDATE rooms SET wallet_balance = wallet_balance - ? WHERE id = ?', (commission, room['id']))
            conn.execute('INSERT INTO orders (product_id, buyer_name, buyer_phone, offered_price, status, commission) VALUES (?, ?, ?, ?, ?, ?)',
                         (product_id, buyer_name, buyer_phone, product['price'], 'accepted', commission))
            conn.commit()
            flash(f'تم تأكيد طلبك! رقم التاجر للتواصل: {room["owner_phone"]}')
    else:
        conn.execute('INSERT INTO orders (product_id, buyer_name, buyer_phone, offered_price, status) VALUES (?, ?, ?, ?, ?)',
                     (product_id, buyer_name, buyer_phone, offered_price, 'pending'))
        conn.commit()
        flash('تم إرسال عرض التفاوض للتاجر! سيظهر رقمك له فور موافقته.')
        
    return redirect(url_for('index'))

@app.route('/handle_offer/<int:order_id>/<action>')
def handle_offer(order_id, action):
    conn = get_db()
    order = conn.execute('SELECT * FROM orders WHERE id = ?', (order_id,)).fetchone()
    product = conn.execute('SELECT * FROM products WHERE id = ?', (order['product_id'],)).fetchone()
    room = conn.execute('SELECT * FROM rooms WHERE id = ?', (product['room_id'],)).fetchone()
    
    if action == 'accept':
        commission = round(order['offered_price'] * 0.10, 2)
        if room['wallet_balance'] >= commission:
            conn.execute('UPDATE rooms SET wallet_balance = wallet_balance - ? WHERE id = ?', (commission, room['id']))
            conn.execute('UPDATE orders SET status = ?, commission = ? WHERE id = ?', ('accepted', commission, order_id))
            flash(f'تم قبول العرض وخصم عمولة {commission} دج. رقم المشتري الآن ظاهر لك.')
        else:
            flash('رصيد محفظتك غير كافٍ لخصم العمولة! يرجى شحن الرصيد.')
    elif action == 'reject':
        conn.execute('UPDATE orders SET status = ? WHERE id = ?', ('rejected', order_id))
        
    conn.commit()
    return redirect(url_for('dashboard', room_id=room['id']))

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
