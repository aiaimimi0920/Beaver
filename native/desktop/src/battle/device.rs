//! One owner thread. WinMM holds raw pointers only while headers are
//! prepared; WebView never schedules audio or sees PCM.
use super::{BLOCK, DEPTH};
use anyhow::{bail, ensure, Result};
use beaver_music::RATE;
use std::{cell::UnsafeCell, mem::size_of, ptr};
use windows_sys::Win32::{
    Foundation::{CloseHandle, HANDLE, WAIT_OBJECT_0, WAIT_TIMEOUT},
    Media::Audio::*,
    System::Threading::{CreateEventW, WaitForSingleObject},
};

const SIZE: u32 = size_of::<WAVEHDR>() as u32;

struct Packet {
    header: WAVEHDR,
    pcm: [[i16; 2]; BLOCK],
}

pub(super) struct Device {
    handle: HWAVEOUT,
    event: HANDLE,
    buffers: Box<[UnsafeCell<Packet>]>,
    prepared: [bool; DEPTH],
}

fn check(code: u32, action: &str) -> Result<()> {
    ensure!(code == 0, "试听设备 {action} 失败（WinMM {code}）");
    Ok(())
}

impl Device {
    pub fn open() -> Result<Self> {
        let format = WAVEFORMATEX {
            wFormatTag: WAVE_FORMAT_PCM as u16,
            nChannels: 2,
            nSamplesPerSec: RATE as u32,
            wBitsPerSample: 16,
            nBlockAlign: 4,
            nAvgBytesPerSec: (4 * RATE) as u32,
            cbSize: 0,
        };
        let mut dev = Self {
            handle: ptr::null_mut(),
            event: ptr::null_mut(),
            prepared: [false; DEPTH],
            buffers: (0..DEPTH)
                .map(|_| {
                    UnsafeCell::new(Packet {
                        header: WAVEHDR::default(),
                        pcm: [[0; 2]; BLOCK],
                    })
                })
                .collect(),
        };
        // SAFETY: auto-reset event lives through waveOutClose. No callback
        // enters Rust. Failed opens don't transfer handle ownership.
        unsafe {
            dev.event = CreateEventW(ptr::null(), 0, 0, ptr::null());
            if dev.event.is_null() {
                return Err(std::io::Error::last_os_error().into());
            }
            let mut handle = ptr::null_mut();
            check(
                waveOutOpen(
                    &mut handle,
                    WAVE_MAPPER,
                    &format,
                    dev.event as usize,
                    0,
                    CALLBACK_EVENT,
                ),
                "打开",
            )?;
            dev.handle = handle;
            check(waveOutPause(handle), "预填")?;
        }
        Ok(dev)
    }

    pub fn queue(&mut self, slot: usize, block: &[[f32; 2]; BLOCK]) -> Result<()> {
        ensure!(!self.prepared[slot], "试听缓冲仍由设备持有");
        // SAFETY: storage is boxed, never resized or touched while in use.
        // Unprepare, not an unsynchronized read of dwFlags, returns ownership.
        unsafe {
            let packet = &mut *self.buffers[slot].get();
            for (dst, src) in packet.pcm.iter_mut().zip(block) {
                *dst = src.map(|x| (x * 32767.).round() as i16);
            }
            packet.header = WAVEHDR {
                lpData: packet.pcm.as_mut_ptr().cast(),
                dwBufferLength: (4 * BLOCK) as u32,
                ..WAVEHDR::default()
            };
            let header = ptr::addr_of_mut!(packet.header);
            check(waveOutPrepareHeader(self.handle, header, SIZE), "准备")?;
            self.prepared[slot] = true;
            check(waveOutWrite(self.handle, header, SIZE), "提交")?;
        }
        Ok(())
    }

    pub fn resume(&self) -> Result<()> {
        // SAFETY: only called on the open owner thread, before close.
        check(unsafe { waveOutRestart(self.handle) }, "播放")
    }

    pub fn wait(&self) -> Result<()> {
        // The finite wait also services cancellation and device-stall checks.
        match unsafe { WaitForSingleObject(self.event, 25) } {
            WAIT_OBJECT_0 | WAIT_TIMEOUT => Ok(()),
            _ => Err(std::io::Error::last_os_error().into()),
        }
    }

    pub fn returned(&mut self, slot: usize) -> Result<bool> {
        ensure!(self.prepared[slot], "未准备的试听缓冲");
        // SAFETY: pass the same address as prepare. The device may still own
        // both header and data, so don't create a Rust reference to either.
        let result = unsafe {
            let header = ptr::addr_of_mut!((*self.buffers[slot].get()).header);
            waveOutUnprepareHeader(self.handle, header, SIZE)
        };
        if result == WAVERR_STILLPLAYING {
            return Ok(false);
        }
        check(result, "回收")?;
        self.prepared[slot] = false;
        Ok(true)
    }

    pub fn close(&mut self) -> Result<()> {
        // SAFETY: reset cancels any in-flight headers, then unprepare every
        // slot before permitting the allocation to go out of scope.
        if !self.handle.is_null() {
            check(unsafe { waveOutReset(self.handle) }, "停止")?;
            for i in 0..DEPTH {
                if self.prepared[i] && !self.returned(i)? {
                    bail!("设备没有归还试听缓冲");
                }
            }
            check(unsafe { waveOutClose(self.handle) }, "关闭")?;
            self.handle = ptr::null_mut();
        }
        if !self.event.is_null() {
            if unsafe { CloseHandle(self.event) } == 0 {
                return Err(std::io::Error::last_os_error().into());
            }
            self.event = ptr::null_mut();
        }
        Ok(())
    }
}

impl Drop for Device {
    fn drop(&mut self) {
        if let Err(error) = self.close() {
            // A broken driver can refuse reset. Never free driver-visible
            // memory or close its event in that case, even during unwinding.
            if self.prepared.iter().any(|&v| v) {
                std::mem::forget(std::mem::take(&mut self.buffers));
            }
            eprintln!("battle audio cleanup: {error}");
        }
    }
}
