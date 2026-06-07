<template>
  <div class="tech-backdrop" aria-hidden="true">
    <div class="tech-backdrop-grid" />
    <div class="tech-backdrop-beam tech-backdrop-beam--1" />
    <div class="tech-backdrop-beam tech-backdrop-beam--2" />
    <canvas ref="canvasRef" class="tech-backdrop-canvas" />
  </div>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue'

const canvasRef = ref(null)
let raf = 0
let onResize = () => {}

onMounted(() => {
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return

  const canvas = canvasRef.value
  if (!canvas) return
  const ctx = canvas.getContext('2d', { alpha: true })
  if (!ctx) return

  const state = {
    w: 0,
    h: 0,
    dpr: 1,
    particles: []
  }

  function resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    state.dpr = dpr
    state.w = window.innerWidth
    state.h = window.innerHeight
    canvas.width = Math.floor(state.w * dpr)
    canvas.height = Math.floor(state.h * dpr)
    canvas.style.width = `${state.w}px`
    canvas.style.height = `${state.h}px`
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    const n = Math.min(72, Math.floor((state.w * state.h) / 22000))
    state.particles = Array.from({ length: n }, () => ({
      x: Math.random() * state.w,
      y: Math.random() * state.h,
      vx: (Math.random() - 0.5) * 0.35,
      vy: (Math.random() - 0.5) * 0.35,
      r: Math.random() * 1.2 + 0.35
    }))
  }

  onResize = resize

  function step() {
    const { w, h, particles } = state
    ctx.clearRect(0, 0, w, h)

    for (const p of particles) {
      p.x += p.vx
      p.y += p.vy
      if (p.x < 0 || p.x > w) p.vx *= -1
      if (p.y < 0 || p.y > h) p.vy *= -1
      p.x = Math.max(0, Math.min(w, p.x))
      p.y = Math.max(0, Math.min(h, p.y))
    }

    const linkDist = Math.min(140, Math.max(90, w / 14))
    for (let i = 0; i < particles.length; i++) {
      for (let j = i + 1; j < particles.length; j++) {
        const a = particles[i]
        const b = particles[j]
        const dx = a.x - b.x
        const dy = a.y - b.y
        const d = Math.hypot(dx, dy)
        if (d < linkDist) {
          const alpha = (1 - d / linkDist) * 0.22
          ctx.strokeStyle = `rgba(129, 140, 248, ${alpha})`
          ctx.lineWidth = 0.6
          ctx.beginPath()
          ctx.moveTo(a.x, a.y)
          ctx.lineTo(b.x, b.y)
          ctx.stroke()
        }
      }
    }

    for (const p of particles) {
      ctx.beginPath()
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2)
      ctx.fillStyle = 'rgba(165, 180, 252, 0.55)'
      ctx.fill()
    }

    raf = requestAnimationFrame(step)
  }

  resize()
  raf = requestAnimationFrame(step)
  window.addEventListener('resize', onResize)
})

onBeforeUnmount(() => {
  cancelAnimationFrame(raf)
  window.removeEventListener('resize', onResize)
})
</script>

<style scoped>
.tech-backdrop {
  position: fixed;
  inset: 0;
  z-index: 0;
  pointer-events: none;
  overflow: hidden;
}

.tech-backdrop-grid {
  position: absolute;
  inset: 0;
  background-image: linear-gradient(rgba(99, 102, 241, 0.055) 1px, transparent 1px),
    linear-gradient(90deg, rgba(99, 102, 241, 0.055) 1px, transparent 1px);
  background-size: 52px 52px;
  animation: techGridScroll 38s linear infinite;
  opacity: 0.65;
  mask-image: radial-gradient(ellipse 85% 70% at 50% 35%, black 0%, transparent 72%);
}

@keyframes techGridScroll {
  0% {
    background-position: 0 0, 0 0;
  }
  100% {
    background-position: 52px 52px, 52px 52px;
  }
}

.tech-backdrop-beam {
  position: absolute;
  width: 140%;
  height: 2px;
  left: -20%;
  background: linear-gradient(
    90deg,
    transparent,
    rgba(129, 140, 248, 0.35),
    rgba(167, 139, 250, 0.2),
    transparent
  );
  opacity: 0.35;
  filter: blur(0.5px);
  animation: techBeam 14s ease-in-out infinite;
}

.tech-backdrop-beam--1 {
  top: 22%;
  transform: rotate(-8deg);
  animation-duration: 18s;
}

.tech-backdrop-beam--2 {
  top: 58%;
  transform: rotate(5deg);
  animation-name: techBeam2;
  animation-duration: 22s;
  animation-delay: -6s;
  opacity: 0.22;
}

@keyframes techBeam {
  0%,
  100% {
    transform: translateX(-8%) rotate(-8deg);
    opacity: 0.2;
  }
  50% {
    transform: translateX(8%) rotate(-8deg);
    opacity: 0.45;
  }
}

@keyframes techBeam2 {
  0%,
  100% {
    transform: translateX(6%) rotate(5deg);
    opacity: 0.12;
  }
  50% {
    transform: translateX(-6%) rotate(5deg);
    opacity: 0.32;
  }
}

.tech-backdrop-canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  display: block;
  opacity: 0.85;
}

@media (prefers-reduced-motion: reduce) {
  .tech-backdrop-grid,
  .tech-backdrop-beam {
    animation: none;
  }
  .tech-backdrop-canvas {
    opacity: 0.35;
  }
}

:global(body.light-mode) .tech-backdrop-grid {
  opacity: 0.08;
  background-image: linear-gradient(rgba(99, 102, 241, 0.07) 1px, transparent 1px),
    linear-gradient(90deg, rgba(99, 102, 241, 0.07) 1px, transparent 1px);
}

:global(body.light-mode) .tech-backdrop-beam {
  opacity: 0.03;
}

:global(body.light-mode) .tech-backdrop-canvas {
  opacity: 0.1;
}
</style>
