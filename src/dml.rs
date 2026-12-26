//! File-list parsers: Wizard101 serves its list as XML (`.xml`), Pirate101 only
//! in KingsIsle's binary DML format (`.bin`).

use std::collections::HashMap;

use quick_xml::events::Event;
use quick_xml::Reader;

use crate::errors::WizPatchError;

const IGNORED: &[&str] = &["_TableList", "About"];

#[derive(Debug, Clone)]
pub enum Field {
    Int(i64),
    Text(String),
}

impl Field {
    pub fn as_i64(&self) -> Option<i64> {
        match self {
            Field::Int(v) => Some(*v),
            Field::Text(s) => s.parse().ok(),
        }
    }

    pub fn as_str(&self) -> Option<&str> {
        match self {
            Field::Text(s) => Some(s.as_str()),
            Field::Int(_) => None,
        }
    }
}

pub type Record = HashMap<String, Field>;

/// Parses the XML file list. Matches the Python
/// `parse_records_from_xml`: returns `{"records": [...]}`.
pub fn parse_records_from_xml(data: &[u8]) -> Result<HashMap<String, Vec<Record>>, WizPatchError> {
    let text = std::str::from_utf8(data)
        .map_err(|e| WizPatchError::Xml(format!("invalid utf-8: {e}")))?;
    let mut reader = Reader::from_str(text);
    reader.config_mut().trim_text(true);

    let mut buf = Vec::new();
    let mut records: Vec<Record> = Vec::new();

    let mut depth: usize = 0;
    let mut table_skip_depth: Option<usize> = None;
    let mut current_record: Option<Record> = None;
    let mut current_field: Option<String> = None;

    loop {
        match reader.read_event_into(&mut buf)? {
            Event::Start(e) => {
                depth += 1;
                let name = String::from_utf8(e.name().as_ref().to_vec())?;

                if depth == 2 && IGNORED.contains(&name.as_str()) {
                    table_skip_depth = Some(depth);
                    continue;
                }
                if table_skip_depth.is_some() {
                    continue;
                }

                match depth {
                    3 => current_record = Some(HashMap::new()),
                    4 => current_field = Some(name),
                    _ => {}
                }
            }
            Event::End(_) => {
                if let Some(skip) = table_skip_depth {
                    if depth == skip {
                        table_skip_depth = None;
                    }
                }

                if depth == 3 {
                    if let Some(rec) = current_record.take() {
                        records.push(rec);
                    }
                } else if depth == 4 {
                    current_field = None;
                }
                depth = depth.saturating_sub(1);
            }
            Event::Text(t) => {
                if table_skip_depth.is_some() {
                    continue;
                }
                if let (Some(rec), Some(field)) =
                    (current_record.as_mut(), current_field.as_ref())
                {
                    let raw = t.unescape().map_err(|e| WizPatchError::Xml(e.to_string()))?;
                    let value = if !raw.is_empty() && raw.chars().all(|c| c.is_ascii_digit()) {
                        Field::Int(raw.parse().unwrap_or(0))
                    } else {
                        Field::Text(raw.into_owned())
                    };
                    rec.insert(field.clone(), value);
                }
            }
            Event::Eof => break,
            _ => {}
        }
        buf.clear();
    }

    let mut out = HashMap::new();
    out.insert("records".to_string(), records);
    Ok(out)
}

/// Reads a binary DML file. Every table is a record count, a template naming
/// its fields, then the records; each message starts with a service and type
/// byte and its own length.
struct DmlReader<'a> {
    data: &'a [u8],
    at: usize,
}

impl<'a> DmlReader<'a> {
    fn take(&mut self, count: usize) -> Result<&'a [u8], WizPatchError> {
        let bytes = self
            .at
            .checked_add(count)
            .and_then(|end| self.data.get(self.at..end))
            .ok_or_else(|| WizPatchError::Protocol("file list ends early".into()))?;
        self.at += count;
        Ok(bytes)
    }

    fn array<const N: usize>(&mut self) -> Result<[u8; N], WizPatchError> {
        Ok(self.take(N)?.try_into().expect("take returned N bytes"))
    }

    fn string(&mut self) -> Result<String, WizPatchError> {
        let len = u16::from_le_bytes(self.array()?) as usize;
        Ok(self.take(len)?.iter().map(|&b| b as char).collect())
    }

    /// Whether a message of this type comes next.
    fn next_is(&self, kind: u8) -> bool {
        self.data.get(self.at..self.at + 2) == Some(&[DML_SERVICE, kind][..])
    }

    /// Enters a message of this type; returns where it ends.
    fn message(&mut self, kind: u8) -> Result<usize, WizPatchError> {
        if !self.next_is(kind) {
            return Err(WizPatchError::Protocol(format!(
                "unexpected data in the file list at {}",
                self.at
            )));
        }
        let start = self.at;
        self.at += 2;
        Ok(start + u16::from_le_bytes(self.array()?) as usize)
    }

    fn value(&mut self, kind: u8) -> Result<Field, WizPatchError> {
        Ok(match kind {
            1 => Field::Int(u64::from_le_bytes(self.array()?) as i64),
            2 => Field::Int(i32::from_le_bytes(self.array()?) as i64),
            3 => Field::Int(u32::from_le_bytes(self.array()?) as i64),
            4 => Field::Text(f32::from_le_bytes(self.array()?).to_string()),
            5 => Field::Int(i8::from_le_bytes(self.array()?) as i64),
            6 => Field::Int(u8::from_le_bytes(self.array()?) as i64),
            7 => Field::Int(u16::from_le_bytes(self.array()?) as i64),
            8 => Field::Text(f64::from_le_bytes(self.array()?).to_string()),
            9 => Field::Text(self.string()?),
            other => {
                return Err(WizPatchError::Protocol(format!(
                    "unknown field type {other} in the file list"
                )))
            }
        })
    }
}

const DML_SERVICE: u8 = 2;
const DML_TEMPLATE: u8 = 1;
const DML_RECORD: u8 = 2;

/// Parses the binary file list into the same shape as [`parse_records_from_xml`].
pub fn parse_records_from_bin(data: &[u8]) -> Result<HashMap<String, Vec<Record>>, WizPatchError> {
    let mut reader = DmlReader { data, at: 0 };
    let mut records = Vec::new();
    while reader.at < data.len() {
        reader.take(4)?; // record count; the records are self-delimiting
        let end = reader.message(DML_TEMPLATE)?;
        let mut fields = Vec::new();
        let mut table = String::new();
        while reader.at < end {
            let name = reader.string()?;
            let [kind, _flags] = reader.array()?;
            if name == "_TargetTable" {
                table = reader.string()?;
            } else {
                fields.push((name, kind));
            }
        }
        while reader.next_is(DML_RECORD) {
            reader.message(DML_RECORD)?;
            let mut record = HashMap::new();
            for (name, kind) in &fields {
                record.insert(name.clone(), reader.value(*kind)?);
            }
            if !IGNORED.contains(&table.as_str()) {
                records.push(record);
            }
        }
    }
    Ok(HashMap::from([("records".to_string(), records)]))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn string(text: &str) -> Vec<u8> {
        [&(text.len() as u16).to_le_bytes()[..], text.as_bytes()].concat()
    }

    fn message(kind: u8, body: Vec<u8>) -> Vec<u8> {
        let len = (body.len() + 4) as u16;
        [&[DML_SERVICE, kind][..], &len.to_le_bytes(), &body].concat()
    }

    fn table(name: &str, files: &[(&str, u32)]) -> Vec<u8> {
        let template = [
            string("SrcFileName"), vec![9, 0], string("CRC"), vec![3, 0],
            string("_TargetTable"), vec![9, 0], string(name),
        ];
        let mut out = (files.len() as u32).to_le_bytes().to_vec();
        out.extend(message(DML_TEMPLATE, template.concat()));
        for (file, crc) in files {
            out.extend(message(DML_RECORD, [string(file), crc.to_le_bytes().to_vec()].concat()));
        }
        out
    }

    #[test]
    fn reads_every_table_but_the_index() {
        let list = [
            table("_TableList", &[("Base", 0)]),
            table("Base", &[("Bin/Pirate.exe", 0xFFFF_FFFF), ("Data/Root.wad", 7)]),
            table("Empty", &[]),
            table("Extra", &[("Data/Zone.wad", 9)]),
        ]
        .concat();
        let parsed = parse_records_from_bin(&list).unwrap();
        let found: Vec<_> = parsed["records"]
            .iter()
            .map(|r| (r["SrcFileName"].as_str().unwrap(), r["CRC"].as_i64().unwrap()))
            .collect();
        assert_eq!(
            found,
            [("Bin/Pirate.exe", 0xFFFF_FFFF), ("Data/Root.wad", 7), ("Data/Zone.wad", 9)]
        );
        for cut in [3, 20, list.len() - 1] {
            assert!(parse_records_from_bin(&list[..cut]).is_err());
        }
    }
}
