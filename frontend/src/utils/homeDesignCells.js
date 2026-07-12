export function upsertCell(cells, x, y, roomId) {
  const next = (cells || []).filter((c) => !(c.x === x && c.y === y))
  next.push({ x, y, roomId })
  return next
}

export function eraseCell(cells, x, y) {
  return (cells || []).filter((c) => !(c.x === x && c.y === y))
}

export function roomColor(roomId) {
  const h = (Number(roomId) * 47) % 360
  return `hsla(${h}, 55%, 45%, 0.45)`
}

/** 简易外轮廓：每个格子四个角，去掉内部边后得到点列（矩形并集周界；连通块用包围盒四点亦可首版） */
export function cellsToRoomPolygons(cells, gridSize = 0.5) {
  const byRoom = new Map()
  for (const c of cells || []) {
    if (!byRoom.has(c.roomId)) byRoom.set(c.roomId, [])
    byRoom.get(c.roomId).push(c)
  }
  const out = new Map()
  for (const [roomId, list] of byRoom) {
    let minX = Infinity
    let minY = Infinity
    let maxX = -Infinity
    let maxY = -Infinity
    for (const c of list) {
      minX = Math.min(minX, c.x)
      minY = Math.min(minY, c.y)
      maxX = Math.max(maxX, c.x)
      maxY = Math.max(maxY, c.y)
    }
    const g = gridSize
    out.set(roomId, {
      points: [
        { x: minX * g, y: minY * g },
        { x: (maxX + 1) * g, y: minY * g },
        { x: (maxX + 1) * g, y: (maxY + 1) * g },
        { x: minX * g, y: (maxY + 1) * g },
      ],
    })
  }
  return out
}

export function cellsInRect(cells, x0, y0, x1, y1) {
  const minX = Math.min(x0, x1)
  const maxX = Math.max(x0, x1)
  const minY = Math.min(y0, y1)
  const maxY = Math.max(y0, y1)
  return (cells || []).filter(
    (c) => c.x >= minX && c.x <= maxX && c.y >= minY && c.y <= maxY,
  )
}
