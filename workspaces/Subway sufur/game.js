// Subway Surfur Game
class SubwaySurfurGame {
    constructor() {
        this.canvas = document.getElementById('game-canvas');
        this.ctx = this.canvas.getContext('2d');

        // Game dimensions
        this.canvas.width = 800;
        this.canvas.height = 600;

        // Game state
        this.gameState = 'menu'; // 'menu', 'playing', 'gameOver'
        this.score = 0;
        this.speed = 2;
        this.maxSpeed = 10;
        this.gameOver = false;
        this.lastLane = 0;

        // Player
        this.player = {
            x: 400,
            y: 500,
            width: 40,
            height: 60,
            lane: 1, // 0 = left, 1 = center, 2 = right
            laneX: [200, 400, 600],
            color: '#ff6b6b'
        };

        // Ground layer for parallax effect
        this.groundOffset = 0;

        // Obstacles and coins
        this.obstacles = [];
        this.coins = [];
        this.backgroundObjects = [];

        // Particles
        this.particles = [];

        // Spawn timers
        this.spawnTimer = 0;
        this.difficulty = 1;

        // Animation frame
        this.animationFrame = null;

        // Input handling
        this.keys = {};

        // Initialize
        this.init();
    }

    init() {
        this.bindEvents();
        this.createBackgroundObjects();
        this.startMenu();
    }

    bindEvents() {
        // Keyboard events
        window.addEventListener('keydown', (e) => {
            this.keys[e.key.toLowerCase()] = true;
            this.handleInput();
        });

        window.addEventListener('keyup', (e) => {
            this.keys[e.key.toLowerCase()] = false;
        });

        // Mouse events for mobile/touch
        this.canvas.addEventListener('touchstart', (e) => {
            e.preventDefault();
            const rect = this.canvas.getBoundingClientRect();
            const x = e.touches[0].clientX - rect.left;
            if (x < rect.width / 2) {
                this.movePlayer(-1);
            } else {
                this.movePlayer(1);
            }
        });

        // Button events
        document.getElementById('start-btn').addEventListener('click', () => {
            this.startGame();
        });

        document.getElementById('restart-btn').addEventListener('click', () => {
            this.startGame();
        });
    }

    createBackgroundObjects() {
        // Create trees and obstacles for background
        for (let i = 0; i < 10; i++) {
            this.backgroundObjects.push({
                x: Math.random() * this.canvas.width,
                y: this.canvas.height - 150,
                width: 30,
                height: 80,
                type: 'tree'
            });
        }
    }

    startMenu() {
        this.gameState = 'menu';
        document.getElementById('game-start-screen').classList.remove('hidden');
        document.getElementById('game-over').classList.add('hidden');
    }

    startGame() {
        // Reset game state
        this.gameState = 'playing';
        this.score = 0;
        this.speed = 2;
        this.gameOver = false;
        this.lastLane = 0;
        this.obstacles = [];
        this.coins = [];
        this.particles = [];
        this.spawnTimer = 0;
        this.difficulty = 1;
        this.groundOffset = 0;

        // Reset player
        this.player.lane = 1;
        this.player.x = this.player.laneX[1];

        // Hide menus
        document.getElementById('game-start-screen').classList.add('hidden');
        document.getElementById('game-over').classList.add('hidden');
        document.getElementById('score').textContent = 'Score: 0';
        document.getElementById('speed-value').textContent = '0';
        document.getElementById('game-over .final-score').textContent = 'Score: 0';
    }

    handleInput() {
        if (this.gameState !== 'playing') return;

        // Only move once per key press
        if (this.keys['arrowleft'] || this.keys['a']) {
            if (!this.keys['a']) {
                this.movePlayer(-1);
                this.keys['a'] = true;
            }
        }

        if (this.keys['arrowright'] || this.keys['d']) {
            if (!this.keys['d']) {
                this.movePlayer(1);
                this.keys['d'] = true;
            }
        }
    }

    movePlayer(direction) {
        const newLane = this.player.lane + direction;
        if (newLane >= 0 && newLane <= 2) {
            this.player.lane = newLane;
            this.player.x = this.player.laneX[newLane];
        }
    }

    spawnObstacles() {
        if (Math.random() < 0.02) {
            const lane = Math.floor(Math.random() * 3);
            this.obstacles.push({
                lane: lane,
                x: this.player.laneX[lane],
                y: -60,
                width: 40,
                height: 60,
                speed: this.speed * (0.8 + Math.random() * 0.4),
                type: 'spike'
            });
        }
    }

    spawnCoins() {
        if (Math.random() < 0.03) {
            const lane = Math.floor(Math.random() * 3);
            this.coins.push({
                lane: lane,
                x: this.player.laneX[lane],
                y: -30,
                width: 25,
                height: 25,
                speed: this.speed * 0.8,
                collected: false
            });
        }
    }

    checkCollisions() {
        // Check obstacle collisions
        for (let i = this.obstacles.length - 1; i >= 0; i--) {
            const obs = this.obstacles[i];
            if (this.collides(this.player, obs)) {
                this.gameOver = true;
                this.spawnParticles(this.player.x, this.player.y, '#ff4757', 20);
                break;
            }
            if (obs.y > this.canvas.height) {
                this.obstacles.splice(i, 1);
            }
        }

        // Check coin collisions
        for (let i = this.coins.length - 1; i >= 0; i--) {
            const coin = this.coins[i];
            if (this.collides(this.player, coin)) {
                coin.collected = true;
                this.score += 10;
                this.spawnParticles(coin.x + coin.width/2, coin.y + coin.height/2, '#ffd700', 15);
                this.coins.splice(i, 1);
            } else if (coin.y > this.canvas.height) {
                this.coins.splice(i, 1);
            }
        }
    }

    collides(a, b) {
        return a.x < b.x + b.width &&
               a.x + a.width > b.x &&
               a.y < b.y + b.height &&
               a.y + a.height > b.y;
    }

    spawnParticles(x, y, color, count) {
        for (let i = 0; i < count; i++) {
            this.particles.push({
                x: x,
                y: y,
                vx: (Math.random() - 0.5) * 10,
                vy: (Math.random() - 0.5) * 10 - 5,
                life: 1,
                color: color,
                size: Math.random() * 4 + 2
            });
        }
    }

    updateParticles() {
        for (let i = this.particles.length - 1; i >= 0; i--) {
            const p = this.particles[i];
            p.x += p.vx;
            p.y += p.vy;
            p.vy += 0.2; // Gravity
            p.life -= 0.02;

            if (p.life <= 0) {
                this.particles.splice(i, 1);
            }
        }
    }

    update() {
        if (this.gameState !== 'playing') return;

        // Update difficulty based on score
        this.difficulty = 1 + (this.score / 1000);
        this.speed = Math.min(2 + this.difficulty * 0.5, this.maxSpeed);

        // Update spawn timers
        this.spawnTimer++;
        if (this.spawnTimer > 60) {
            this.spawnObstacles();
            this.spawnCoins();
            this.spawnTimer = 0;
        }

        // Update obstacles
        for (let i = this.obstacles.length - 1; i >= 0; i--) {
            const obs = this.obstacles[i];
            obs.x = this.player.laneX[obs.lane];
            obs.y += obs.speed;
        }

        // Update coins
        for (let i = this.coins.length - 1; i >= 0; i--) {
            const coin = this.coins[i];
            coin.x = this.player.laneX[coin.lane];
            coin.y += coin.speed;
        }

        // Update player lane position smoothly
        const targetX = this.player.laneX[this.player.lane];
        this.player.x += (targetX - this.player.x) * 0.2;

        // Update scroll effect
        this.groundOffset += this.speed * 2;
        if (this.groundOffset > 100) {
            this.groundOffset = 0;
        }

        // Update particles
        this.updateParticles();

        // Check collisions
        this.checkCollisions();

        // Update score
        if (!this.gameOver) {
            this.score += 1;
            document.getElementById('score').textContent = 'Score: ' + this.score;
            document.getElementById('speed-value').textContent = Math.floor(this.speed * 10);
        }

        if (this.gameOver) {
            this.endGame();
        }
    }

    draw() {
        // Clear canvas
        this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);

        // Draw sky gradient
        const gradient = this.ctx.createLinearGradient(0, 0, 0, this.canvas.height);
        gradient.addColorStop(0, '#1a2a6c');
        gradient.addColorStop(0.5, '#2c3e50');
        gradient.addColorStop(1, '#1a3c3c');
        this.ctx.fillStyle = gradient;
        this.ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);

        // Draw ground
        this.ctx.fillStyle = '#2c5f2c';
        this.ctx.fillRect(0, this.canvas.height - 40, this.canvas.width, 40);

        // Draw ground strips with parallax effect
        this.ctx.strokeStyle = 'rgba(255, 255, 255, 0.1)';
        this.ctx.lineWidth = 2;
        for (let i = 0; i < 10; i++) {
            const x = (i * 100 - this.groundOffset * 0.5) % this.canvas.width;
            this.ctx.beginPath();
            this.ctx.moveTo(x, this.canvas.height - 40);
            this.ctx.lineTo(x, this.canvas.height);
            this.ctx.stroke();
        }

        // Draw lane lines
        this.ctx.strokeStyle = 'rgba(255, 255, 255, 0.3)';
        this.ctx.setLineDash([10, 20]);
        for (let laneX of [200, 400, 600]) {
            this.ctx.beginPath();
            this.ctx.moveTo(laneX, this.canvas.height - 40);
            this.ctx.lineTo(laneX, 200);
            this.ctx.stroke();
        }
        this.ctx.setLineDash([]);

        // Draw player
        this.ctx.fillStyle = this.player.color;
        this.ctx.fillRect(this.player.x, this.player.y, this.player.width, this.player.height);

        // Draw player face
        this.ctx.fillStyle = '#fff';
        this.ctx.fillRect(this.player.x + 10, this.player.y + 15, 10, 5);

        // Draw obstacles
        for (const obs of this.obstacles) {
            this.ctx.fillStyle = '#8b4513';
            this.ctx.fillRect(obs.x, obs.y, obs.width, obs.height);

            // Spike top
            this.ctx.fillStyle = '#654321';
            this.ctx.beginPath();
            this.ctx.moveTo(obs.x, obs.y);
            this.ctx.lineTo(obs.x + obs.width, obs.y);
            this.ctx.lineTo(obs.x + obs.width / 2, obs.y - 20);
            this.ctx.closePath();
            this.ctx.fill();
        }

        // Draw coins
        for (const coin of this.coins) {
            this.ctx.beginPath();
            this.ctx.arc(coin.x + coin.width / 2, coin.y + coin.height / 2, coin.width / 2, 0, Math.PI * 2);
            this.ctx.fillStyle = '#ffd700';
            this.ctx.fill();
            this.ctx.strokeStyle = '#fff';
            this.ctx.lineWidth = 2;
            this.ctx.stroke();
        }

        // Draw particles
        for (const p of this.particles) {
            this.ctx.fillStyle = p.color;
            this.ctx.globalAlpha = p.life;
            this.ctx.fillRect(p.x, p.y, p.size, p.size);
            this.ctx.globalAlpha = 1;
        }

        // Draw lane indicators
        const laneIndicators = document.querySelectorAll('.lane-indicator');
        laneIndicators.forEach((indicator, index) => {
            if (index === this.player.lane) {
                indicator.classList.add('active');
            } else {
                indicator.classList.remove('active');
            }
        });
    }

    render() {
        this.draw();

        if (this.gameState !== 'playing') {
            this.animationFrame = requestAnimationFrame(() => this.render());
            return;
        }

        this.animationFrame = requestAnimationFrame(() => this.render());
    }

    gameLoop() {
        this.update();
        this.render();
    }

    endGame() {
        document.getElementById('game-over').classList.remove('hidden');
        document.getElementById('game-over .final-score').textContent = 'Score: ' + this.score;
        this.gameState = 'gameOver';
    }

    start() {
        this.gameLoop();
    }
}

// Initialize game when DOM is ready
document.addEventListener('DOMContentLoaded', () => {
    const game = new SubwaySurfurGame();
    game.start();
});