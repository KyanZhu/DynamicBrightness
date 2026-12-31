use super::Display;
use brightness_core::brightness;
use windows::{
    core::Interface,
    Win32::Graphics::{Direct3D::D3D_DRIVER_TYPE_UNKNOWN, Direct3D11::*, Dxgi::*, Gdi::*},
};

struct Desktop {
    device: ID3D11Device,
    ctx: ID3D11DeviceContext,
    dup: IDXGIOutputDuplication,
    staging: Option<ID3D11Texture2D>,
    last: Option<f64>,
}
impl Desktop {
    unsafe fn open(d: &Display) -> Option<Self> {
        let factory: IDXGIFactory1 = CreateDXGIFactory1().ok()?;
        for i in 0..32 {
            let Ok(adapter) = factory.EnumAdapters1(i) else {
                break;
            };
            for j in 0..32 {
                let Ok(output) = adapter.EnumOutputs(j) else {
                    break;
                };
                if output.GetDesc().ok()?.Monitor.0 as usize != d.handle {
                    continue;
                }
                let (mut device, mut ctx) = (None, None);
                let adapter: IDXGIAdapter = adapter.cast().ok()?;
                D3D11CreateDevice(
                    &adapter,
                    D3D_DRIVER_TYPE_UNKNOWN,
                    Default::default(),
                    D3D11_CREATE_DEVICE_BGRA_SUPPORT,
                    None,
                    D3D11_SDK_VERSION,
                    Some(&mut device),
                    None,
                    Some(&mut ctx),
                )
                .ok()?;
                let device = device?;
                let dup = output
                    .cast::<IDXGIOutput1>()
                    .ok()?
                    .DuplicateOutput(&device)
                    .ok()?;
                return Some(Self {
                    device,
                    ctx: ctx?,
                    dup,
                    staging: None,
                    last: None,
                });
            }
        }
        None
    }
    unsafe fn read(&mut self, step: usize) -> Option<f64> {
        let mut frame = None;
        if let Err(e) = self
            .dup
            .AcquireNextFrame(25, &mut Default::default(), &mut frame)
        {
            return if e.code() == DXGI_ERROR_WAIT_TIMEOUT {
                self.last
            } else {
                None
            };
        }
        let result = frame.and_then(|f| self.measure(f, step));
        self.dup.ReleaseFrame().ok()?;
        self.last = result;
        result
    }
    unsafe fn measure(&mut self, f: IDXGIResource, step: usize) -> Option<f64> {
        let tex: ID3D11Texture2D = f.cast().ok()?;
        let mut desc = D3D11_TEXTURE2D_DESC::default();
        tex.GetDesc(&mut desc);
        if self.staging.is_none() {
            desc.Usage = D3D11_USAGE_STAGING;
            desc.BindFlags = 0;
            desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ.0 as u32;
            desc.MiscFlags = 0;
            self.device
                .CreateTexture2D(&desc, None, Some(&mut self.staging))
                .ok()?;
        }
        let stage = self.staging.as_ref()?;
        self.ctx.CopyResource(stage, &tex);
        let mut map = D3D11_MAPPED_SUBRESOURCE::default();
        self.ctx
            .Map(stage, 0, D3D11_MAP_READ, 0, Some(&mut map))
            .ok()?;
        let bytes = std::slice::from_raw_parts(
            map.pData as *const u8,
            map.RowPitch as usize * desc.Height as usize,
        );
        let value = brightness(
            bytes,
            desc.Width as usize,
            desc.Height as usize,
            map.RowPitch as usize,
            step,
        );
        self.ctx.Unmap(stage, 0);
        Some(value)
    }
}

unsafe fn gdi([x, y, right, bottom]: [i32; 4], step: usize) -> Option<f64> {
    let (w, h) = (right - x, bottom - y);
    if w <= 0 || h <= 0 {
        return None;
    }
    let screen = GetDC(None);
    if screen.is_invalid() {
        return None;
    }
    let dc = CreateCompatibleDC(Some(screen));
    let info = BITMAPINFO {
        bmiHeader: BITMAPINFOHEADER {
            biSize: std::mem::size_of::<BITMAPINFOHEADER>() as u32,
            biWidth: w,
            biHeight: -h,
            biPlanes: 1,
            biBitCount: 32,
            ..Default::default()
        },
        ..Default::default()
    };
    let mut bits = std::ptr::null_mut();
    let mut value = None;
    if let Ok(bmp) = CreateDIBSection(Some(screen), &info, DIB_RGB_COLORS, &mut bits, None, 0) {
        let old = SelectObject(dc, bmp.into());
        if !old.is_invalid()
            && BitBlt(dc, 0, 0, w, h, Some(screen), x, y, SRCCOPY).is_ok()
            && GdiFlush().as_bool()
            && !bits.is_null()
        {
            let buf = std::slice::from_raw_parts(bits as *const u8, w as usize * h as usize * 4);
            value = Some(brightness(
                buf,
                w as usize,
                h as usize,
                w as usize * 4,
                step,
            ));
        }
        let _ = SelectObject(dc, old);
        let _ = DeleteObject(bmp.into());
    }
    let _ = DeleteDC(dc);
    ReleaseDC(None, screen);
    value
}

pub struct Capture {
    desktop: Option<Desktop>,
    bounds: [i32; 4],
}
impl Capture {
    pub fn new(d: &Display) -> Self {
        Self {
            desktop: unsafe { Desktop::open(d) },
            bounds: d.bounds,
        }
    }
    pub fn sample(&mut self, low_power: bool) -> Option<f64> {
        unsafe {
            let step = if low_power { 24 } else { 10 };
            if let Some(v) = self.desktop.as_mut().and_then(|d| d.read(step)) {
                return Some(v);
            }
            self.desktop = None;
            gdi(self.bounds, step)
        }
    }
}
