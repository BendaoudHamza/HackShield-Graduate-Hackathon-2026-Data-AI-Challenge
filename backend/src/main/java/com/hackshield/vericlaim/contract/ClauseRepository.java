package com.hackshield.vericlaim.contract;

import com.hackshield.vericlaim.config.VeriClaimProperties;
import com.hackshield.vericlaim.domain.Clause;
import jakarta.annotation.PostConstruct;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * Parses the policy wording into citable clauses.
 *
 * <p>The contract is read from Markdown at startup rather than hard-coded, so editing
 * {@code data/synthetic-dataset/contracts/auto-policy-synthetic.md} changes what the reasoner can
 * cite. Headings of the form {@code ## Clause C-01 - Collision damage} define the clause id and
 * title; everything up to the next heading is the clause body.
 */
@Component
public class ClauseRepository {

    private static final Logger log = LoggerFactory.getLogger(ClauseRepository.class);

    private static final Pattern HEADING = Pattern.compile(
            "(?m)^##\\s*(?:Clause\\s+)?([A-Z]-?\\d{1,3})\\s*[-–:]?\\s*(.*)$");

    private final VeriClaimProperties properties;
    private final List<Clause> clauses = new ArrayList<>();
    private String contractSource = "unavailable";

    public ClauseRepository(VeriClaimProperties properties) {
        this.properties = properties;
    }

    @PostConstruct
    void load() {
        Path path = Path.of(properties.getData().getRoot(), "synthetic-dataset", "contracts",
                "auto-policy-synthetic.md");
        if (!Files.isReadable(path)) {
            log.error("Contract not readable at {}; no clause can be cited.", path.toAbsolutePath());
            return;
        }
        try {
            String markdown = Files.readString(path, StandardCharsets.UTF_8);
            clauses.addAll(parse(markdown));
            contractSource = path.toAbsolutePath().toString();
            log.info("Loaded {} clauses from {}", clauses.size(), contractSource);
        } catch (Exception e) {
            log.error("Could not parse the contract at {}: {}", path.toAbsolutePath(), e.toString());
        }
    }

    static List<Clause> parse(String markdown) {
        List<Clause> parsed = new ArrayList<>();
        Matcher matcher = HEADING.matcher(markdown);
        List<int[]> spans = new ArrayList<>();
        List<String> ids = new ArrayList<>();
        List<String> titles = new ArrayList<>();
        while (matcher.find()) {
            spans.add(new int[] {matcher.start(), matcher.end()});
            ids.add(matcher.group(1).trim());
            titles.add(matcher.group(2).trim());
        }
        for (int i = 0; i < spans.size(); i++) {
            int bodyStart = spans.get(i)[1];
            int bodyEnd = i + 1 < spans.size() ? spans.get(i + 1)[0] : markdown.length();
            String body = markdown.substring(bodyStart, bodyEnd).trim();
            parsed.add(new Clause(ids.get(i), titles.get(i), body));
        }
        return parsed;
    }

    public List<Clause> findAll() {
        return List.copyOf(clauses);
    }

    public Optional<Clause> findById(String clauseId) {
        return clauses.stream().filter(c -> c.clauseId().equalsIgnoreCase(clauseId)).findFirst();
    }

    public String contractSource() {
        return contractSource;
    }

    public boolean isEmpty() {
        return clauses.isEmpty();
    }
}
