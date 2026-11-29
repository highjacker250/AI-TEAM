# Subway Surfur - Game

A Subway Surfer-style endless runner game built with HTML5 Canvas and JavaScript.

## Features

- **3-Lane Gameplay**: Move left and right between three lanes to avoid obstacles
- **Collision Detection**: Player dies on obstacle collision
- **Collectibles**: Gather coins to increase score
- **Dynamic Speed**: Game speeds up as your score increases
- **Modern Graphics**: Neon glow effects, gradient backgrounds, and particle effects
- **Responsive Controls**: Keyboard (Arrow keys, A/D) and touch support
- **Score Tracking**: Real-time score display

## Controls

- **Left/Backward**: Arrow Left or A
- **Right/Forward**: Arrow Right or D
- **Mobile**: Tap left half to move left, right half to move right

## Files

- `index.html` - Game structure and UI elements
- `styles.css` - Styling with gradients, animations, and glow effects
- `game.js` - Core game logic, rendering, and mechanics

## How to Play

1. Click "Start Game" or press any key
2. Use left/right controls to move between lanes
3. Avoid obstacles (spikes)
4. Collect coins for bonus points
5. Survive as long as possible to get the highest score

## Technical Details

- Pure HTML5 Canvas for rendering
- JavaScript ES6 class-based architecture
- requestAnimationFrame for smooth 60 FPS gameplay
- Collision detection using AABB (Axis-Aligned Bounding Box)
- Particle system for visual effects
- Parallax ground effect for depth

## Game Elements

| Element | Color | Effect |
|---------|-------|--------|
| Player | Red gradient | Player character |
| Obstacles | Brown spikes | Game over on collision |
| Coins | Gold | +10 points each |
| Lane indicators | Green pulse | Shows current lane |

## Installation

Simply open `index.html` in any modern web browser (Chrome, Firefox, Edge, Safari).

## License

Free to use and modify. Built for educational purposes and game development learning.